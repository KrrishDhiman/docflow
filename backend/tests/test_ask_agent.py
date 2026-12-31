"""Ask agent: the LLM picks a tool, code runs it, the LLM writes the answer (scripted fake LLM)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from docflow.schemas.ask import AskToolChoice
from docflow.services import ask
from docflow.services.ask import (
    AskCitation,
    _finish_answer,
    build_spend_filters,
    format_spend_evidence,
    validate_readonly_sql,
)
from docflow.services.llm import DemoLLMProvider


class ScriptedLLM:
    """Fake LLM: returns a fixed tool choice and a fixed answer, records what it was shown."""

    def __init__(self, choice: AskToolChoice | None, answer: str, fail: bool = False) -> None:
        self.choice = choice
        self.answer = answer
        self.fail = fail
        self.seen_context: str | None = None

    def choose_tool(self, question: str) -> AskToolChoice | None:
        if self.fail:
            raise RuntimeError("429 rate limit")
        return self.choice

    def answer_question(self, question: str, context: str) -> tuple[str, Any]:
        self.seen_context = context
        return self.answer, None


CITE = AskCitation(document_id="d1", filename="inv-1.pdf", page=1, bbox={}, quote="q")
ROWS = [
    {"currency": "INR", "invoice_count": 1, "total_spend": 704.0, "avg_total": 704.0},
    {"currency": "USD", "invoice_count": 2, "total_spend": 790.63, "avg_total": 395.32},
]


def test_filters_use_bound_parameters_only() -> None:
    choice = AskToolChoice(
        tool="spend_summary", vendor="x'; DROP TABLE users;--", month=4, year=2026, currency="usd"
    )
    where, params = build_spend_filters(choice)
    assert "DROP" not in where and "users" not in where
    assert params["month_num"] == 4 and params["year_num"] == 2026 and params["cur"] == "USD"
    assert "DROP TABLE" in params["vendor_pat"]  # value stays in params, never in the SQL text


def test_evidence_keeps_currencies_separate() -> None:
    text = format_spend_evidence(ROWS)
    assert "INR 704.00" in text and "USD 790.63" in text
    assert "never add" in text
    assert format_spend_evidence([]) == ""


def test_not_found_drops_citations() -> None:
    answer, cites = _finish_answer("NOT_FOUND: Your name is not in the documents.", [CITE])
    assert answer == "Your name is not in the documents." and cites == []
    answer, cites = _finish_answer("Total is USD 99.00.", [CITE])
    assert cites == [CITE]


def test_generated_sql_is_read_only() -> None:
    assert validate_readonly_sql(ask.LATEST_CTE + " SELECT 1").lower().startswith("with")


@pytest.mark.asyncio
async def test_agent_uses_tool_output_as_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_spend(session: Any, *, tenant_id: uuid.UUID, choice: AskToolChoice):  # type: ignore[no-untyped-def]
        return "SELECT 1", ROWS, [CITE]

    monkeypatch.setattr(ask, "run_spend_summary", fake_spend)
    llm = ScriptedLLM(
        AskToolChoice(tool="spend_summary"), "No budget is set. Spend was USD 790.63."
    )
    result = await ask.answer_workspace_question(
        None,  # type: ignore[arg-type]
        tenant_id=uuid.uuid4(),
        question="Did we spend too much?",
        llm=llm,  # type: ignore[arg-type]
    )
    assert result.route == "agent_sql"
    assert llm.seen_context and "USD 790.63" in llm.seen_context
    assert result.citations == [CITE] and result.sql_rows == ROWS


@pytest.mark.asyncio
async def test_agent_none_tool_has_no_evidence_and_no_citations() -> None:
    llm = ScriptedLLM(AskToolChoice(tool="none"), "NOT_FOUND: I can only answer from invoices.")
    result = await ask.answer_workspace_question(
        None,  # type: ignore[arg-type]
        tenant_id=uuid.uuid4(),
        question="hi",
        llm=llm,  # type: ignore[arg-type]
    )
    assert result.route == "agent_none" and result.citations == []
    assert llm.seen_context == ""


@pytest.mark.asyncio
async def test_falls_back_to_keyword_route_when_llm_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    async def fake_sql(session: Any, *, tenant_id: uuid.UUID, question: str):  # type: ignore[no-untyped-def]
        seen.append("sql")
        return "SELECT 1", [{"currency": "USD", "invoice_count": 1, "total_spend": 5.0}], []

    monkeypatch.setattr(ask, "sql_query_extractions", fake_sql)
    result = await ask.answer_workspace_question(
        None,  # type: ignore[arg-type]
        tenant_id=uuid.uuid4(),
        question="total spend?",
        llm=ScriptedLLM(None, "", fail=True),  # type: ignore[arg-type]
    )
    assert seen == ["sql"] and result.route == "sql"


@pytest.mark.asyncio
async def test_demo_provider_keeps_keyword_routing(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_sql(session: Any, *, tenant_id: uuid.UUID, question: str):  # type: ignore[no-untyped-def]
        return "SELECT 1", [{"currency": "USD", "invoice_count": 1, "total_spend": 5.0}], []

    monkeypatch.setattr(ask, "sql_query_extractions", fake_sql)
    result = await ask.answer_workspace_question(
        None,  # type: ignore[arg-type]
        tenant_id=uuid.uuid4(),
        question="total?",
        llm=DemoLLMProvider(),
    )
    assert result.route == "sql"
