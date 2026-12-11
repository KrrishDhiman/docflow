"""Hybrid vector + full-text search with Reciprocal Rank Fusion (RRF) and optional reranking."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from docflow.services.embeddings import EmbeddingProviderProtocol, get_embedding_provider

SearchMode = Literal["vector", "fts", "hybrid", "hybrid_rerank"]
TOKEN_RE = re.compile(r"[a-z0-9]+")
FTS_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "did",
    "do",
    "does",
    "for",
    "from",
    "how",
    "in",
    "includes",
    "include",
    "is",
    "it",
    "many",
    "mentions",
    "mention",
    "much",
    "of",
    "on",
    "or",
    "paid",
    "pay",
    "show",
    "that",
    "the",
    "this",
    "to",
    "total",
    "was",
    "we",
    "were",
    "what",
    "which",
    "who",
    "with",
}


def _build_fts_query(raw_query: str) -> str:
    """Build an OR-joined Postgres tsquery string from meaningful query terms."""
    parts: list[str] = []
    # Preserve alphanumeric codes like INV-2043 as phrase or hyphen token plus individual words
    for raw_tok in re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", raw_query.lower()):
        if raw_tok in FTS_STOPWORDS or len(raw_tok) < 2:
            continue
        if "-" in raw_tok:
            sub = " <-> ".join(p for p in raw_tok.split("-") if p)
            if sub:
                parts.append(f"({sub})")
        else:
            parts.append(raw_tok)
    if not parts:
        fallback = TOKEN_RE.findall(raw_query.lower())
        parts = fallback[:6]
    return " | ".join(dict.fromkeys(parts))


@dataclass(slots=True)
class SearchHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page: int
    text: str
    bbox: dict[str, Any]
    score: float
    vec_rank: int | None = None
    fts_rank: int | None = None


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def reciprocal_rank_fusion(
    vector_rows: list[dict[str, Any]],
    fts_rows: list[dict[str, Any]],
    *,
    k: int = 60,
    limit: int = 10,
) -> list[SearchHit]:
    """Merge ranked vector and FTS candidate lists using Reciprocal Rank Fusion."""
    merged: dict[uuid.UUID, SearchHit] = {}

    for rank, row in enumerate(vector_rows, start=1):
        cid = uuid.UUID(str(row["chunk_id"]))
        merged[cid] = SearchHit(
            chunk_id=cid,
            document_id=uuid.UUID(str(row["document_id"])),
            filename=str(row["filename"]),
            page=int(row["page"]),
            text=str(row["text"]),
            bbox=dict(row["bbox"] or {}),
            score=1.0 / (k + rank),
            vec_rank=rank,
        )

    for rank, row in enumerate(fts_rows, start=1):
        cid = uuid.UUID(str(row["chunk_id"]))
        if cid in merged:
            merged[cid].score += 1.0 / (k + rank)
            merged[cid].fts_rank = rank
        else:
            merged[cid] = SearchHit(
                chunk_id=cid,
                document_id=uuid.UUID(str(row["document_id"])),
                filename=str(row["filename"]),
                page=int(row["page"]),
                text=str(row["text"]),
                bbox=dict(row["bbox"] or {}),
                score=1.0 / (k + rank),
                fts_rank=rank,
            )

    ranked = sorted(merged.values(), key=lambda h: h.score, reverse=True)
    return ranked[:limit]


def rerank_hits(query: str, hits: list[SearchHit], limit: int) -> list[SearchHit]:
    """Lightweight deterministic cross-signal reranker boosting exact phrase & rare token hits."""
    q_tokens = TOKEN_RE.findall(query.lower())
    q_set = set(q_tokens)
    q_lower = query.lower().strip()

    for hit in hits:
        text_lower = hit.text.lower()
        t_tokens = set(TOKEN_RE.findall(text_lower))
        overlap = len(q_set & t_tokens) / max(1, len(q_set))
        exact_bonus = 0.35 if q_lower and q_lower in text_lower else 0.0
        # Reward alphanumeric identifiers (e.g. INV-2043) appearing verbatim
        code_bonus = sum(
            0.2 for tok in q_tokens if any(ch.isdigit() for ch in tok) and tok in text_lower
        )
        hit.score = round(hit.score * 10.0 + overlap + exact_bonus + code_bonus, 6)

    return sorted(hits, key=lambda h: h.score, reverse=True)[:limit]


async def hybrid_search(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    query: str,
    limit: int = 8,
    mode: SearchMode = "hybrid",
    embedder: EmbeddingProviderProtocol | None = None,
) -> list[SearchHit]:
    """Execute pgvector + Postgres FTS query under tenant RLS and fuse rankings."""
    clean_query = query.strip()
    if not clean_query:
        return []

    candidate_limit = max(limit * 3, 20)
    vec_rows: list[dict[str, Any]] = []
    fts_rows: list[dict[str, Any]] = []

    if mode in ("vector", "hybrid", "hybrid_rerank"):
        emb_provider = embedder or get_embedding_provider()
        q_vec = _vector_literal(emb_provider.embed_query(clean_query))
        vec_sql = text(
            """
            SELECT
                c.id AS chunk_id,
                c.document_id,
                d.filename,
                c.page,
                c.text,
                c.bbox,
                1 - (c.embedding <=> CAST(:qvec AS vector)) AS sim
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE c.tenant_id = :tid
              AND c.embedding IS NOT NULL
            ORDER BY c.embedding <=> CAST(:qvec AS vector)
            LIMIT :lim
            """
        )
        res = await session.execute(
            vec_sql, {"qvec": q_vec, "tid": str(tenant_id), "lim": candidate_limit}
        )
        vec_rows = [dict(r._mapping) for r in res.fetchall()]

    if mode in ("fts", "hybrid", "hybrid_rerank"):
        ts_expr = _build_fts_query(clean_query)
        if ts_expr:
            fts_sql = text(
                """
                SELECT
                    c.id AS chunk_id,
                    c.document_id,
                    d.filename,
                    c.page,
                    c.text,
                    c.bbox,
                    ts_rank_cd(c.tsv, to_tsquery('english', :q)) AS rank_score
                FROM chunks c
                JOIN documents d ON d.id = c.document_id
                WHERE c.tenant_id = :tid
                  AND c.tsv @@ to_tsquery('english', :q)
                ORDER BY rank_score DESC
                LIMIT :lim
                """
            )
            res = await session.execute(
                fts_sql, {"q": ts_expr, "tid": str(tenant_id), "lim": candidate_limit}
            )
            fts_rows = [dict(r._mapping) for r in res.fetchall()]

        # Substring fallback for invoice codes like INV-2043 if FTS stemmer drops punctuation
        if not fts_rows:
            like_sql = text(
                """
                SELECT
                    c.id AS chunk_id,
                    c.document_id,
                    d.filename,
                    c.page,
                    c.text,
                    c.bbox,
                    0.5 AS rank_score
                FROM chunks c
                JOIN documents d ON d.id = c.document_id
                WHERE c.tenant_id = :tid
                  AND c.text ILIKE :pattern
                LIMIT :lim
                """
            )
            res = await session.execute(
                like_sql,
                {"tid": str(tenant_id), "pattern": f"%{clean_query}%", "lim": candidate_limit},
            )
            fts_rows = [dict(r._mapping) for r in res.fetchall()]

    if mode == "vector":
        return [
            SearchHit(
                chunk_id=uuid.UUID(str(r["chunk_id"])),
                document_id=uuid.UUID(str(r["document_id"])),
                filename=str(r["filename"]),
                page=int(r["page"]),
                text=str(r["text"]),
                bbox=dict(r["bbox"] or {}),
                score=float(r["sim"]),
                vec_rank=idx,
            )
            for idx, r in enumerate(vec_rows[:limit], start=1)
        ]

    if mode == "fts":
        return [
            SearchHit(
                chunk_id=uuid.UUID(str(r["chunk_id"])),
                document_id=uuid.UUID(str(r["document_id"])),
                filename=str(r["filename"]),
                page=int(r["page"]),
                text=str(r["text"]),
                bbox=dict(r["bbox"] or {}),
                score=float(r["rank_score"]),
                fts_rank=idx,
            )
            for idx, r in enumerate(fts_rows[:limit], start=1)
        ]

    fused = reciprocal_rank_fusion(vec_rows, fts_rows, limit=candidate_limit)
    if mode == "hybrid_rerank":
        return rerank_hits(clean_query, fused, limit=limit)
    return fused[:limit]
