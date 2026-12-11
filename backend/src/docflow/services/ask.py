"""Read-only SQL + Hybrid RAG Ask agent with strict SQL validation and citations."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from docflow.services.llm import LLMProviderProtocol, get_llm_provider
from docflow.services.search import SearchHit, hybrid_search

NUMERIC_INTENT_RE = re.compile(
    r"\b(how much|how many|total|sum|spend|spent|paid|"
    r"count|average|avg|top|highest|lowest|monthly)\b",
    re.I,
)

FORBIDDEN_SQL_RE = re.compile(
    r"\b(?:insert|update|delete|drop|alter|truncate|create|grant|revoke|copy|execute|call|do)\b"
    r"|\bpg_[a-z0-9_]*\b|\binformation_schema\b",
    re.I,
)

MONTH_MAP = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}


@dataclass(slots=True)
class AskCitation:
    document_id: str
    filename: str
    page: int
    bbox: dict[str, Any]
    quote: str


@dataclass(slots=True)
class AskResult:
    answer: str
    route: str  # "sql" | "vector_search" | "hybrid"
    sql_query: str | None
    sql_rows: list[dict[str, Any]]
    citations: list[AskCitation]


def validate_readonly_sql(sql: str) -> str:
    """Ensure SQL is a single read-only SELECT statement without comments or DDL/DML."""
    cleaned = sql.strip().rstrip(";")
    if not cleaned:
        raise ValueError("Empty SQL query")
    if ";" in cleaned or "--" in cleaned or "/*" in cleaned or "*/" in cleaned:
        raise ValueError("Disallowed SQL syntax detected")
    if not re.match(r"^(select|with)\b", cleaned, re.I):
        raise ValueError("Only SELECT queries are permitted")
    if FORBIDDEN_SQL_RE.search(cleaned):
        raise ValueError("Forbidden SQL keyword or system table reference detected")
    return cleaned


def classify_ask_route(question: str) -> str:
    """Decide whether a question needs SQL aggregation or hybrid document search."""
    if NUMERIC_INTENT_RE.search(question):
        return "sql"
    return "vector_search"


def _extract_month_filter(question: str) -> int | None:
    lower = question.lower()
    for name, num in MONTH_MAP.items():
        if re.search(rf"\b{name}\b", lower):
            return num
    return None


def _extract_vendor_hint(question: str, known_vendors: list[str]) -> str | None:
    q_lower = question.lower()
    for v in sorted(known_vendors, key=len, reverse=True):
        if v and v.lower() in q_lower:
            return v
        first_word = v.split()[0].lower() if v else ""
        if len(first_word) >= 3 and re.search(rf"\b{re.escape(first_word)}\b", q_lower):
            return v
    return None


async def sql_query_extractions(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    question: str,
) -> tuple[str, list[dict[str, Any]], list[AskCitation]]:
    """Run read-only tenant-scoped SQL over latest approved extractions per document."""
    vendors_res = await session.execute(
        text(
            """
            WITH latest_extractions AS (
                SELECT DISTINCT ON (document_id)
                    document_id,
                    status,
                    fields
                FROM extractions
                WHERE tenant_id = :tid
                ORDER BY document_id, version DESC
            )
            SELECT DISTINCT fields->>'vendor' AS vendor
            FROM latest_extractions
            WHERE status = 'approved'
              AND coalesce(fields->>'vendor', '') <> ''
            """
        ),
        {"tid": str(tenant_id)},
    )
    known_vendors = [str(r[0]) for r in vendors_res.fetchall()]
    vendor_hint = _extract_vendor_hint(question, known_vendors)
    month_num = _extract_month_filter(question)

    where_clauses = ["e.status = 'approved'"]
    params: dict[str, Any] = {"tid": str(tenant_id)}

    if vendor_hint:
        where_clauses.append("e.fields->>'vendor' ILIKE :vendor_pat")
        params["vendor_pat"] = f"%{vendor_hint}%"
    if month_num is not None:
        where_clauses.append("EXTRACT(MONTH FROM NULLIF(e.fields->>'date', '')::date) = :month_num")
        params["month_num"] = month_num

    where_sql = " AND ".join(where_clauses)
    latest_cte = """
        WITH latest_extractions AS (
            SELECT DISTINCT ON (ex.document_id)
                ex.document_id,
                ex.status,
                ex.fields,
                ex.field_bboxes,
                UPPER(COALESCE(NULLIF(TRIM(ex.fields->>'currency'), ''), 'USD')) AS currency
            FROM extractions ex
            WHERE ex.tenant_id = :tid
            ORDER BY ex.document_id, ex.version DESC
        )
    """
    is_count = bool(re.search(r"\b(how many|count)\b", question, re.I))
    is_top = bool(re.search(r"\b(top|by vendor|highest|breakdown)\b", question, re.I))

    if is_top:
        sql = f"""
            {latest_cte}
            SELECT
                coalesce(e.fields->>'vendor', 'Unknown') AS vendor,
                e.currency,
                COUNT(*) AS invoice_count,
                ROUND(COALESCE(SUM((e.fields->>'total')::numeric), 0), 2) AS total_spend
            FROM latest_extractions e
            WHERE {where_sql}
            GROUP BY 1, 2
            ORDER BY e.currency ASC, total_spend DESC
            LIMIT 10
        """
    elif is_count:
        sql = f"""
            {latest_cte}
            SELECT
                e.currency,
                COUNT(*) AS invoice_count,
                ROUND(COALESCE(SUM((e.fields->>'total')::numeric), 0), 2) AS total_spend
            FROM latest_extractions e
            WHERE {where_sql}
            GROUP BY 1
            ORDER BY e.currency ASC
        """
    else:
        sql = f"""
            {latest_cte}
            SELECT
                coalesce(e.fields->>'vendor', 'All Vendors') AS vendor,
                e.currency,
                COUNT(*) AS invoice_count,
                ROUND(COALESCE(SUM((e.fields->>'total')::numeric), 0), 2) AS total_spend,
                ROUND(COALESCE(AVG((e.fields->>'total')::numeric), 0), 2) AS avg_total
            FROM latest_extractions e
            WHERE {where_sql}
            GROUP BY 1, 2
            ORDER BY e.currency ASC, total_spend DESC
            LIMIT 10
        """

    safe_sql = validate_readonly_sql(sql)
    rows_res = await session.execute(text(safe_sql), params)
    sql_rows = [
        {k: (float(v) if hasattr(v, "as_tuple") else v) for k, v in dict(r._mapping).items()}
        for r in rows_res.fetchall()
    ]

    # Fetch matching source documents for citations
    cite_sql = validate_readonly_sql(
        f"""
        {latest_cte}
        SELECT
            d.id AS document_id,
            d.filename,
            e.fields->>'vendor' AS vendor,
            e.fields->>'invoice_number' AS invoice_number,
            e.fields->>'date' AS date,
            e.currency,
            e.fields->>'total' AS total,
            e.field_bboxes
        FROM latest_extractions e
        JOIN documents d ON d.id = e.document_id
        WHERE {where_sql}
        ORDER BY d.id
        LIMIT 8
        """
    )
    cite_res = await session.execute(text(cite_sql), params)
    citations: list[AskCitation] = []
    for r in cite_res.fetchall():
        m = r._mapping
        fb = dict(m["field_bboxes"] or {})
        total_box = fb.get("total") or {}
        citations.append(
            AskCitation(
                document_id=str(m["document_id"]),
                filename=str(m["filename"]),
                page=int(total_box.get("page", 1)),
                bbox=dict(total_box),
                quote=(
                    f"{m['vendor']} ({m['invoice_number'] or 'N/A'}) on {m['date'] or 'N/A'}: "
                    f"{m['currency']} {m['total']}"
                ),
            )
        )
    return safe_sql.strip(), sql_rows, citations


async def answer_workspace_question(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    question: str,
    force_route: str | None = None,
    llm: LLMProviderProtocol | None = None,
) -> AskResult:
    """Answer a user question across workspace documents using SQL or Hybrid RAG."""
    route = force_route or classify_ask_route(question)
    provider = llm or get_llm_provider()

    if route == "sql":
        sql_query, sql_rows, citations = await sql_query_extractions(
            session, tenant_id=tenant_id, question=question
        )
        if not sql_rows or all(r.get("invoice_count", 0) == 0 for r in sql_rows):
            # Fallback to hybrid search if SQL returned empty
            hits = await hybrid_search(session, tenant_id=tenant_id, query=question, limit=5)
            return _build_rag_result(question, hits, provider, route="hybrid")

        lines = []
        for row in sql_rows:
            cur = row.get("currency", "USD")
            if "vendor" in row:
                lines.append(
                    f"{row['vendor']} ({cur}): {row.get('invoice_count', 0)} invoice(s), "
                    f"total {cur} {row.get('total_spend', 0):.2f}"
                )
            else:
                lines.append(
                    f"{cur}: {row.get('invoice_count', 0)} invoice(s), "
                    f"total spend {cur} {row.get('total_spend', 0):.2f}"
                )
        summary = "SQL aggregation result:\n" + "\n".join(f"- {ln}" for ln in lines)
        if citations:
            summary += "\nSources: " + ", ".join(
                f"{c.filename} (p.{c.page})" for c in citations[:5]
            )
        return AskResult(
            answer=summary,
            route="sql",
            sql_query=sql_query,
            sql_rows=sql_rows,
            citations=citations,
        )

    hits = await hybrid_search(
        session, tenant_id=tenant_id, query=question, limit=5, mode="hybrid_rerank"
    )
    return _build_rag_result(question, hits, provider, route="vector_search")


def _build_rag_result(
    question: str,
    hits: list[SearchHit],
    provider: LLMProviderProtocol,
    *,
    route: str,
) -> AskResult:
    citations = [
        AskCitation(
            document_id=str(h.document_id),
            filename=h.filename,
            page=h.page,
            bbox=h.bbox,
            quote=h.text[:240],
        )
        for h in hits
    ]
    context = "\n".join(f"[{h.filename} p.{h.page}] {h.text[:400]}" for h in hits)
    answer, _ = provider.answer_question(question, context)
    return AskResult(
        answer=answer,
        route=route,
        sql_query=None,
        sql_rows=[],
        citations=citations,
    )
