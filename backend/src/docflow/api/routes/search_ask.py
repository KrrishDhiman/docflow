"""Hybrid search (GET /search) and streaming RAG/SQL Q&A (POST /ask) endpoints."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from docflow.api.deps import Principal, get_tenant_db, require_roles
from docflow.services.ask import answer_workspace_question
from docflow.services.search import SearchMode, hybrid_search

router = APIRouter(tags=["search-ask"])


class SearchHitOut(BaseModel):
    chunk_id: str
    document_id: str
    filename: str
    page: int
    text: str
    bbox: dict[str, Any]
    score: float
    vec_rank: int | None = None
    fts_rank: int | None = None


class SearchResponse(BaseModel):
    query: str
    mode: str
    hits: list[SearchHitOut]


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    stream: bool = True
    force_route: str | None = None


class CitationOut(BaseModel):
    document_id: str
    filename: str
    page: int
    bbox: dict[str, Any]
    quote: str


class AskResponse(BaseModel):
    answer: str
    route: str
    sql_query: str | None = None
    sql_rows: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[CitationOut] = Field(default_factory=list)


@router.get("/search", response_model=SearchResponse)
async def search_documents(
    q: str = Query(min_length=1, max_length=500),
    limit: int = Query(default=8, ge=1, le=50),
    mode: SearchMode = Query(default="hybrid_rerank"),
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> SearchResponse:
    hits = await hybrid_search(
        db,
        tenant_id=principal.tenant_id,
        query=q,
        limit=limit,
        mode=mode,
    )
    return SearchResponse(
        query=q,
        mode=mode,
        hits=[
            SearchHitOut(
                chunk_id=str(h.chunk_id),
                document_id=str(h.document_id),
                filename=h.filename,
                page=h.page,
                text=h.text,
                bbox=h.bbox,
                score=h.score,
                vec_rank=h.vec_rank,
                fts_rank=h.fts_rank,
            )
            for h in hits
        ],
    )


@router.post("/ask", response_model=None)
async def ask_documents(
    payload: AskRequest,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> StreamingResponse | JSONResponse:
    result = await answer_workspace_question(
        db,
        tenant_id=principal.tenant_id,
        question=payload.question,
        force_route=payload.force_route,
    )

    citations_data = [
        {
            "document_id": c.document_id,
            "filename": c.filename,
            "page": c.page,
            "bbox": c.bbox,
            "quote": c.quote,
        }
        for c in result.citations
    ]

    if not payload.stream:
        return JSONResponse(
            content={
                "answer": result.answer,
                "route": result.route,
                "sql_query": result.sql_query,
                "sql_rows": result.sql_rows,
                "citations": citations_data,
            }
        )

    async def sse_generator() -> AsyncIterator[str]:
        meta_payload = {
            "route": result.route,
            "sql_query": result.sql_query,
            "sql_rows": result.sql_rows,
        }
        yield f"event: meta\ndata: {json.dumps(meta_payload)}\n\n"
        words = result.answer.split(" ")
        for idx, token in enumerate(words):
            piece = token if idx == 0 else f" {token}"
            yield f"event: token\ndata: {json.dumps({'token': piece})}\n\n"
        yield f"event: citations\ndata: {json.dumps({'citations': citations_data})}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(sse_generator(), media_type="text/event-stream")
