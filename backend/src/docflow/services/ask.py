"""Read-only SQL + Hybrid RAG Ask agent with strict SQL validation and citations."""

from __future__ import annotations

import asyncio
import re
import uuid
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from docflow.schemas.ask import AskToolChoice
from docflow.services.llm import LLMProviderProtocol, get_llm_provider
from docflow.services.search import SearchHit, hybrid_search

logger = structlog.get_logger(__name__)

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


LATEST_CTE = """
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


async def _fetch_citations(
    session: AsyncSession, where_sql: str, params: dict[str, Any]
) -> list[AskCitation]:
    """Source documents (max 8) behind a spend query, as citations."""
    cite_sql = validate_readonly_sql(
        f"""
        {LATEST_CTE}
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
    return citations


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
    latest_cte = LATEST_CTE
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

    citations = await _fetch_citations(session, where_sql, params)
    return safe_sql.strip(), sql_rows, citations


GROUP_BY_SQL = {
    "currency": ("e.currency", "e.currency"),
    "vendor": (
        "coalesce(e.fields->>'vendor', 'Unknown') AS vendor, e.currency",
        "1, 2",
    ),
    "month": (
        "TO_CHAR(NULLIF(e.fields->>'date', '')::date, 'YYYY-MM') AS month, e.currency",
        "1, 2",
    ),
}


def build_spend_filters(choice: AskToolChoice) -> tuple[str, dict[str, Any]]:
    """WHERE clause and bound parameters for spend_summary. Values are never inlined."""
    where = ["e.status = 'approved'"]
    params: dict[str, Any] = {}
    if choice.vendor:
        where.append("e.fields->>'vendor' ILIKE :vendor_pat")
        params["vendor_pat"] = f"%{choice.vendor.strip()[:80]}%"
    if choice.month is not None:
        where.append("EXTRACT(MONTH FROM NULLIF(e.fields->>'date', '')::date) = :month_num")
        params["month_num"] = choice.month
    if choice.year is not None:
        where.append("EXTRACT(YEAR FROM NULLIF(e.fields->>'date', '')::date) = :year_num")
        params["year_num"] = choice.year
    if choice.currency:
        where.append("e.currency = :cur")
        params["cur"] = choice.currency.strip().upper()[:3]
    return " AND ".join(where), params


async def run_spend_summary(
    session: AsyncSession, *, tenant_id: uuid.UUID, choice: AskToolChoice
) -> tuple[str, list[dict[str, Any]], list[AskCitation]]:
    """Tool 1: read-only, tenant-scoped totals over the latest approved extraction per document."""
    where_sql, params = build_spend_filters(choice)
    params["tid"] = str(tenant_id)
    select_cols, group_cols = GROUP_BY_SQL[choice.group_by]
    sql = validate_readonly_sql(
        f"""
        {LATEST_CTE}
        SELECT
            {select_cols},
            COUNT(*) AS invoice_count,
            ROUND(COALESCE(SUM((e.fields->>'total')::numeric), 0), 2) AS total_spend,
            ROUND(COALESCE(AVG((e.fields->>'total')::numeric), 0), 2) AS avg_total
        FROM latest_extractions e
        WHERE {where_sql}
        GROUP BY {group_cols}
        ORDER BY {group_cols.split(",")[0]} ASC, total_spend DESC
        LIMIT 24
        """
    )
    res = await session.execute(text(sql), params)
    rows = [
        {k: (float(v) if hasattr(v, "as_tuple") else v) for k, v in dict(r._mapping).items()}
        for r in res.fetchall()
    ]
    citations = await _fetch_citations(session, where_sql, params)
    return sql.strip(), rows, citations


def format_spend_evidence(rows: list[dict[str, Any]]) -> str:
    """Evidence text for the LLM. Every number it may quote is spelled out here."""
    if not rows:
        return ""
    lines = []
    for r in rows:
        label = r.get("vendor") or r.get("month") or "all approved documents"
        lines.append(
            f"{label} ({r['currency']}): {r['invoice_count']} document(s), "
            f"total {r['currency']} {r['total_spend']:.2f}, "
            f"average {r['currency']} {r['avg_total']:.2f}"
        )
    return "Approved spend (currencies are separate, never add them):\n" + "\n".join(lines)


NOT_FOUND_PREFIX = "NOT_FOUND:"


def _finish_answer(raw: str, citations: list[AskCitation]) -> tuple[str, list[AskCitation]]:
    """Strip the NOT_FOUND marker; an answer that found nothing carries no citations."""
    text_out = raw.strip()
    if text_out.upper().startswith(NOT_FOUND_PREFIX):
        return text_out[len(NOT_FOUND_PREFIX) :].strip(), []
    return text_out, citations


async def _answer_with_tool(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    question: str,
    choice: AskToolChoice,
    provider: LLMProviderProtocol,
) -> AskResult:
    sql_query: str | None = None
    sql_rows: list[dict[str, Any]] = []
    citations: list[AskCitation] = []
    evidence = ""
    route = "agent_none"

    if choice.tool == "spend_summary":
        route = "agent_sql"
        sql_query, sql_rows, citations = await run_spend_summary(
            session, tenant_id=tenant_id, choice=choice
        )
        evidence = format_spend_evidence(sql_rows)
    elif choice.tool == "search_documents":
        route = "agent_search"
        hits = await hybrid_search(
            session,
            tenant_id=tenant_id,
            query=choice.query or question,
            limit=5,
            mode="hybrid_rerank",
        )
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
        evidence = "\n".join(f"[{h.filename} p.{h.page}] {h.text[:400]}" for h in hits)

    raw, _ = await asyncio.to_thread(provider.answer_question, question, evidence)
    answer, citations = _finish_answer(raw, citations)
    return AskResult(
        answer=answer, route=route, sql_query=sql_query, sql_rows=sql_rows, citations=citations
    )


async def answer_workspace_question(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    question: str,
    force_route: str | None = None,
    llm: LLMProviderProtocol | None = None,
) -> AskResult:
    """Answer a user question across workspace documents using SQL or Hybrid RAG."""
    provider = llm or get_llm_provider()

    if force_route is None:
        # Agent path: the LLM picks one fixed tool, code runs it, the LLM writes the answer.
        # If the LLM cannot be used (demo mode, rate limit, error), fall back to keyword routing.
        try:
            choice = await asyncio.to_thread(provider.choose_tool, question)
        except Exception:
            logger.warning("ask_tool_choice_failed", exc_info=True)
            choice = None
        if choice is not None:
            return await _answer_with_tool(
                session, tenant_id=tenant_id, question=question, choice=choice, provider=provider
            )

    route = force_route or classify_ask_route(question)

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
