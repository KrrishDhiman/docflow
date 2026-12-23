"""Multi-provider LLM adapter (Demo deterministic, OpenAI, Anthropic, Gemini) and prompt loader."""

from __future__ import annotations

import base64
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol, cast

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from docflow.core.config import Settings, get_settings
from docflow.schemas.ask import AskToolChoice
from docflow.schemas.extraction import (
    ClassificationSchema,
    ExtractionFieldsSchema,
    ExtractionPayloadSchema,
    LineItemSchema,
    LLMCallMeta,
    StructuredExtractionPayloadSchema,
)

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"

MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-sonnet-4-5": (3.00, 15.00),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "gemini-3.8-flash": (0.15, 0.60),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.0-flash": (0.10, 0.40),
    "demo-heuristic-v1": (0.0, 0.0),
}

CURRENCY_SYMBOLS = {
    "$": "USD",
    "USD": "USD",
    "€": "EUR",
    "EUR": "EUR",
    "£": "GBP",
    "GBP": "GBP",
    "₹": "INR",
    "INR": "INR",
    "Rs.": "INR",
    "CAD": "CAD",
    "AUD": "AUD",
    "SGD": "SGD",
    "JPY": "JPY",
}


def load_prompt(name: str) -> tuple[str, str]:
    """Load prompt text and its declared version string from src/docflow/prompts/."""
    path = PROMPTS_DIR / f"{name}.txt"
    content = path.read_text(encoding="utf-8")
    first_line = content.splitlines()[0] if content else ""
    version = (
        first_line.split("=", 1)[1].strip() if first_line.startswith("PROMPT_VERSION=") else name
    )
    return content, version


def estimate_cost_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    """Compute estimated USD cost from model token pricing."""
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(model, (1.0, 3.0))
    return round((tokens_in * in_rate + tokens_out * out_rate) / 1_000_000.0, 6)


class LLMProviderProtocol(Protocol):
    """Interface shared by Demo, OpenAI, Anthropic, Gemini, and ScriptedFakeLLM."""

    def classify(self, text: str) -> tuple[ClassificationSchema, LLMCallMeta]: ...

    def extract(
        self,
        text: str,
        tables: list[list[list[str]]] | None = None,
    ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]: ...

    def repair(
        self,
        text: str,
        previous: ExtractionPayloadSchema,
        errors: list[str],
        tables: list[list[list[str]]] | None = None,
    ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]: ...

    def answer_question(self, question: str, context: str) -> tuple[str, LLMCallMeta]: ...

    def choose_tool(self, question: str) -> AskToolChoice | None:
        """Pick the Ask tool for a question; None means "not supported, use keyword routing"."""
        ...


def message_text(content: Any) -> str:
    """Plain text of a chat-model reply.

    Newer Gemini models return a list of blocks (text plus thought signatures)
    instead of a string; keep only the text parts.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts).strip()
    return str(content)


def _parse_money(raw: str) -> float:
    cleaned = re.sub(r"[^0-9.\-]", "", raw.replace(",", ""))
    if not cleaned:
        return 0.0
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return 0.0


def _normalize_date_str(raw: str) -> str:
    raw = raw.strip()
    for fmt in (
        "%Y-%m-%d",
        "%m/%d/%Y",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d %b %Y",
    ):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return raw


def _detect_currency(text: str) -> str:
    for code in ("USD", "EUR", "GBP", "INR", "CAD", "AUD", "SGD", "JPY", "AED"):
        if re.search(rf"\b{code}\b", text):
            return code
    for sym, code in CURRENCY_SYMBOLS.items():
        if sym in text:
            return code
    return "USD"


def _extract_line_items(text: str, tables: list[list[list[str]]] | None) -> list[LineItemSchema]:
    items: list[LineItemSchema] = []
    if tables:
        for table in tables:
            for row in table:
                cells = [c.strip() for c in row if c and c.strip()]
                if len(cells) < 2:
                    continue
                header_joined = " ".join(cells).lower()
                if any(h in header_joined for h in ("description", "qty", "unit price", "item")):
                    continue
                if any(s in header_joined for s in ("subtotal", "total", "tax")):
                    continue
                nums = [_parse_money(c) for c in cells[1:] if re.search(r"\d", c)]
                if len(nums) >= 3:
                    qty, unit_p, amt = nums[-3], nums[-2], nums[-1]
                    items.append(
                        LineItemSchema(
                            description=cells[0],
                            quantity=qty or 1.0,
                            unit_price=unit_p,
                            amount=amt,
                        )
                    )
                elif len(nums) == 1:
                    items.append(
                        LineItemSchema(
                            description=cells[0],
                            quantity=1.0,
                            unit_price=nums[0],
                            amount=nums[0],
                        )
                    )
    if items:
        return items

    # Text fallback: match lines ending with qty, unit_price, amount or qty x unit_price = amount
    pattern_cols = re.compile(
        r"^(?P<desc>[A-Za-z0-9][A-Za-z0-9 &,\-./()]{2,}?)\s+"
        r"(?P<qty>\d+(?:\.\d+)?)\s+"
        r"[$€£₹]?(?P<unit>\d[\d,]*\.\d{2})\s+"
        r"[$€£₹]?(?P<amt>\d[\d,]*\.\d{2})\s*$"
    )
    pattern_simple = re.compile(
        r"^(?P<desc>[A-Za-z0-9][A-Za-z0-9 &,\-./()]{2,}?)\s+[$€£₹]?(?P<amt>\d[\d,]*\.\d{2})\s*$"
    )
    for line in text.splitlines():
        s = line.strip()
        if not s or any(
            k in s.lower()
            for k in ("subtotal", "sub-total", "total", "tax", "vat", "gst", "balance", "invoice")
        ):
            continue
        m = pattern_cols.match(s)
        if m:
            items.append(
                LineItemSchema(
                    description=m.group("desc").strip(),
                    quantity=float(m.group("qty")),
                    unit_price=_parse_money(m.group("unit")),
                    amount=_parse_money(m.group("amt")),
                )
            )
            continue
        m2 = pattern_simple.match(s)
        if m2 and len(m2.group("desc")) >= 4:
            amt = _parse_money(m2.group("amt"))
            items.append(
                LineItemSchema(
                    description=m2.group("desc").strip(), quantity=1.0, unit_price=amt, amount=amt
                )
            )
    return items


class DemoLLMProvider:
    """Zero-cost deterministic extractor/classifier for tests, CI, and public demo mode."""

    def __init__(self, model_name: str = "demo-heuristic-v1") -> None:
        self.model_name = model_name
        self.call_count = 0

    def classify(self, text: str) -> tuple[ClassificationSchema, LLMCallMeta]:
        t0 = time.perf_counter()
        self.call_count += 1
        _, prompt_ver = load_prompt("classify_v1")
        lower = text.lower()
        if "receipt" in lower or "pos" in lower or "thank you for shopping" in lower:
            doc_type = "receipt"
            conf = 0.91
        elif "invoice" in lower or "bill to" in lower or "subtotal" in lower or "total" in lower:
            doc_type = "invoice"
            conf = 0.95
        else:
            doc_type = "other"
            conf = 0.72
        tokens_in = max(20, len(text.split()))
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return (
            ClassificationSchema(doc_type=doc_type, confidence=conf),  # type: ignore[arg-type]
            LLMCallMeta(
                model=self.model_name,
                prompt_version=prompt_ver,
                tokens_in=tokens_in,
                tokens_out=16,
                cost_usd=0.0,
                latency_ms=latency_ms,
            ),
        )

    def extract(
        self,
        text: str,
        tables: list[list[list[str]]] | None = None,
    ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
        t0 = time.perf_counter()
        self.call_count += 1
        _, prompt_ver = load_prompt("extract_v1")

        lines = [
            ln.strip()
            for ln in text.splitlines()
            if ln.strip() and not ln.strip().startswith("[Page")
        ]

        vendor = ""
        m_vendor = re.search(
            r"(?:Vendor|From|Supplier|Merchant|Company)\s*[:\-]\s*(.+)", text, re.I
        )
        if m_vendor:
            vendor = m_vendor.group(1).strip()
        elif lines:
            for cand in lines[:4]:
                if (
                    not re.search(r"invoice|receipt|bill\s+to|date\s*:|page\s*\d", cand, re.I)
                    and len(cand) >= 3
                ):
                    vendor = cand
                    break

        invoice_number = ""
        m_inv = re.search(
            r"(?:Invoice\s*(?:Number|No\.?|#)|Receipt\s*(?:No\.?|#)|Inv\s*#)\s*[:\-]?\s*([A-Z0-9\-/]+)",
            text,
            re.I,
        )
        if m_inv:
            invoice_number = m_inv.group(1).strip()

        date_str = ""
        m_date = re.search(
            r"(?:Invoice\s*Date|Issue\s*Date|Date)\s*[:\-]?\s*"
            r"(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4}|[A-Za-z]{3,9}\s+\d{1,2},\s+\d{4}|\d{1,2}\s+[A-Za-z]{3}\s+\d{4})",
            text,
            re.I,
        )
        if m_date:
            date_str = _normalize_date_str(m_date.group(1))
        else:
            m_any_date = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
            if m_any_date:
                date_str = m_any_date.group(1)

        currency = _detect_currency(text)
        line_items = _extract_line_items(text, tables)

        def _find_amount(label_regex: str) -> float | None:
            m = re.search(
                rf"\b(?:{label_regex})\b\s*[:\-]?\s*(?:USD|EUR|GBP|INR|CAD|AUD)?\s*[$€£₹]?\s*(\d[\d,]*\.\d{{2}})",
                text,
                re.I,
            )
            return _parse_money(m.group(1)) if m else None

        subtotal = _find_amount(r"Sub[\s\-]?total")
        tax = _find_amount(r"(?:Sales\s+)?Tax(?:\s*\([^)]*\))?|VAT|GST")
        # The lookbehinds stop "Sub-total" / "Sub total" being read as the total.
        total = _find_amount(
            r"(?<!sub-)(?<!sub )(?:Grand\s+|Amount\s+|Balance\s+)?Total(?:\s+Due)?"
        )

        subtotal_val = subtotal if subtotal is not None else 0.0
        tax_val = tax if tax is not None else 0.0
        total_val = total if total is not None else 0.0

        confidences = {
            "vendor": 0.94 if vendor else 0.35,
            "invoice_number": 0.95 if invoice_number else 0.40,
            "date": 0.93 if re.match(r"^\d{4}-\d{2}-\d{2}$", date_str) else 0.42,
            "currency": 0.96 if currency else 0.50,
            "subtotal": 0.92 if subtotal is not None else 0.45,
            "tax": 0.90 if tax is not None else 0.70,
            "total": 0.95 if total is not None else 0.40,
        }

        payload = ExtractionPayloadSchema(
            fields=ExtractionFieldsSchema(
                vendor=vendor,
                invoice_number=invoice_number,
                date=date_str,
                currency=currency,
                subtotal=subtotal_val,
                tax=tax_val,
                total=total_val,
                line_items=line_items,
            ),
            confidences=confidences,
        )
        tokens_in = max(40, len(text.split()))
        tokens_out = 120 + len(line_items) * 20
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return payload, LLMCallMeta(
            model=self.model_name,
            prompt_version=prompt_ver,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=0.0,
            latency_ms=latency_ms,
        )

    def repair(
        self,
        text: str,
        previous: ExtractionPayloadSchema,
        errors: list[str],
        tables: list[list[list[str]]] | None = None,
    ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
        """Re-read the document text without fabricating or overwriting printed numbers."""
        t0 = time.perf_counter()
        self.call_count += 1
        _, prompt_ver = load_prompt("repair_v1")

        # Strictly re-read the printed document (never calculate totals to force validation)
        reread_payload, _ = DemoLLMProvider.extract(self, text, tables=tables)
        self.call_count -= 1  # count repair as a single call

        fields = reread_payload.fields.model_copy(deep=True)
        if not fields.date and previous.fields.date:
            fields.date = _normalize_date_str(previous.fields.date)
        elif fields.date:
            fields.date = _normalize_date_str(fields.date)
        if not fields.currency:
            fields.currency = _detect_currency(text)

        confidences = dict(reread_payload.confidences)
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return (
            ExtractionPayloadSchema(fields=fields, confidences=confidences),
            LLMCallMeta(
                model=self.model_name,
                prompt_version=prompt_ver,
                tokens_in=max(40, len(text.split())),
                tokens_out=100,
                cost_usd=0.0,
                latency_ms=latency_ms,
            ),
        )

    def choose_tool(self, question: str) -> AskToolChoice | None:
        return None

    def classify_from_images(
        self, images: list[bytes], text: str
    ) -> tuple[ClassificationSchema, LLMCallMeta]:
        """The demo reader cannot see pictures; it reads the OCR text."""
        return self.classify(text)

    def extract_from_images(
        self,
        images: list[bytes],
        text: str,
        tables: list[list[list[str]]] | None = None,
    ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
        return self.extract(text, tables=tables)

    def answer_question(self, question: str, context: str) -> tuple[str, LLMCallMeta]:
        t0 = time.perf_counter()
        self.call_count += 1
        _, prompt_ver = load_prompt("ask_v1")
        if not context.strip():
            answer = "No matching documents or approved extractions were found for your question."
        else:
            lines = [ln.strip() for ln in context.splitlines() if ln.strip()][:8]
            answer = "Based on the workspace records:\n" + "\n".join(f"- {ln}" for ln in lines)
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        return answer, LLMCallMeta(
            model=self.model_name,
            prompt_version=prompt_ver,
            tokens_in=max(20, len(question.split()) + len(context.split())),
            tokens_out=max(15, len(answer.split())),
            cost_usd=0.0,
            latency_ms=latency_ms,
        )


class LangChainLLMProvider:
    """Multi-provider LangChain adapter (OpenAI, Anthropic, Gemini) with structured outputs."""

    def __init__(self, settings: Settings, provider_name: str | None = None) -> None:
        self._settings = settings
        self._provider = provider_name or settings.llm_provider

    def _build_chat_model(self, *, heavy: bool) -> tuple[Any, str]:
        timeout = self._settings.llm_timeout_seconds
        if self._provider == "openai":
            from langchain_openai import ChatOpenAI

            model_name = (
                self._settings.openai_extract_model
                if heavy
                else self._settings.openai_classify_model
            )
            return (
                ChatOpenAI(
                    model=model_name,
                    api_key=self._settings.openai_api_key,  # type: ignore[arg-type]
                    temperature=0,
                    timeout=timeout,
                ),
                model_name,
            )
        if self._provider == "anthropic":
            from langchain_anthropic import ChatAnthropic

            model_name = self._settings.anthropic_extract_model
            return (
                ChatAnthropic(
                    model_name=model_name,
                    api_key=self._settings.anthropic_api_key,  # type: ignore[arg-type]
                    temperature=0,
                    timeout=timeout,
                    stop=None,
                ),
                model_name,
            )
        if self._provider == "gemini":
            from langchain_google_genai import ChatGoogleGenerativeAI

            model_name = self._settings.gemini_extract_model
            kwargs: dict[str, Any] = {
                "model": model_name,
                "google_api_key": self._settings.google_api_key,
                "timeout": timeout,
            }
            if not model_name.startswith("gemini-3"):
                kwargs["temperature"] = 0
            return ChatGoogleGenerativeAI(**kwargs), model_name
        raise ValueError(f"Unsupported external LLM provider: {self._provider}")

    @staticmethod
    def _is_retryable_rate_limit(exc: Exception) -> float | None:
        """Return wait seconds if exc is a transient 429/503 rate-limit or unavailable error."""
        msg = str(exc).lower()
        retryable = any(
            marker in msg
            for marker in (
                "429",
                "resource_exhausted",
                "rate limit",
                "rate_limit",
                "too many requests",
                "quota",
                "503",
                "unavailable",
            )
        )
        if not retryable:
            return None
        match = re.search(r"retry\s*(?:in|after)\s*([0-9]+(?:\.[0-9]+)?)\s*s", msg)
        if match:
            return min(60.0, max(1.0, float(match.group(1))))
        return 0.0

    def _invoke_with_retry(self, fn: Any, max_attempts: int = 5) -> Any:
        for attempt in range(max_attempts):
            try:
                return fn()
            except Exception as exc:
                hint_wait = self._is_retryable_rate_limit(exc)
                if hint_wait is None or attempt == max_attempts - 1:
                    raise
                delay = hint_wait if hint_wait > 0 else min(60.0, 2.0 * (2**attempt))
                time.sleep(delay)

    def _invoke_structured(
        self,
        *,
        schema: type[BaseModel],
        system_prompt: str,
        user_content: str,
        prompt_version: str,
        heavy: bool,
        images: list[bytes] | None = None,
    ) -> tuple[Any, LLMCallMeta]:
        model, model_name = self._build_chat_model(heavy=heavy)
        structured = model.with_structured_output(schema, include_raw=True)
        human: HumanMessage
        if images:
            parts: list[str | dict[str, Any]] = [{"type": "text", "text": user_content}]
            for img in images:
                b64 = base64.b64encode(img).decode("ascii")
                parts.append(
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
                )
            human = HumanMessage(content=parts)
        else:
            human = HumanMessage(content=user_content)
        t0 = time.perf_counter()
        result = self._invoke_with_retry(
            lambda: structured.invoke([SystemMessage(content=system_prompt), human])
        )
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        parsed = result["parsed"] if isinstance(result, dict) and "parsed" in result else result
        raw_msg = result.get("raw") if isinstance(result, dict) else None
        usage = getattr(raw_msg, "usage_metadata", None) or {}
        tokens_in = int(usage.get("input_tokens", len(user_content.split())))
        tokens_out = int(usage.get("output_tokens", 120))
        cost = estimate_cost_usd(model_name, tokens_in, tokens_out)
        return parsed, LLMCallMeta(
            model=model_name,
            prompt_version=prompt_version,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost,
            latency_ms=latency_ms,
        )

    def classify(self, text: str) -> tuple[ClassificationSchema, LLMCallMeta]:
        prompt, version = load_prompt("classify_v1")
        user_msg = f"<DOCUMENT_TEXT>\n{text[:8000]}\n</DOCUMENT_TEXT>"
        parsed, meta = self._invoke_structured(
            schema=ClassificationSchema,
            system_prompt=prompt,
            user_content=user_msg,
            prompt_version=version,
            heavy=False,
        )
        return cast(ClassificationSchema, parsed), meta

    def classify_from_images(
        self, images: list[bytes], text: str
    ) -> tuple[ClassificationSchema, LLMCallMeta]:
        prompt, version = load_prompt("classify_v1")
        prompt += (
            "\nThe attached page image(s) are the source of truth; the OCR text may be wrong "
            "or empty."
        )
        parsed, meta = self._invoke_structured(
            schema=ClassificationSchema,
            system_prompt=prompt,
            user_content=f"<DOCUMENT_TEXT>\n{text[:8000]}\n</DOCUMENT_TEXT>",
            prompt_version=version + "+image",
            heavy=False,
            images=images,
        )
        return cast(ClassificationSchema, parsed), meta

    def extract_from_images(
        self,
        images: list[bytes],
        text: str,
        tables: list[list[list[str]]] | None = None,
    ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
        prompt, version = load_prompt("extract_image_v1")
        user_msg = (
            f"<DOCUMENT_TEXT>\n{text[:24000]}\n</DOCUMENT_TEXT>\n"
            f"<TABLES>\n{json.dumps(tables or [])}\n</TABLES>"
        )
        parsed, meta = self._invoke_structured(
            schema=StructuredExtractionPayloadSchema,
            system_prompt=prompt,
            user_content=user_msg,
            prompt_version=version,
            heavy=True,
            images=images,
        )
        strict_payload = cast(StructuredExtractionPayloadSchema, parsed)
        return (
            ExtractionPayloadSchema(
                fields=strict_payload.fields,
                confidences=strict_payload.confidences.model_dump(),
            ),
            meta,
        )

    def extract(
        self,
        text: str,
        tables: list[list[list[str]]] | None = None,
    ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
        prompt, version = load_prompt("extract_v1")
        table_json = json.dumps(tables or [])
        user_msg = (
            f"<DOCUMENT_TEXT>\n{text[:24000]}\n</DOCUMENT_TEXT>\n<TABLES>\n{table_json}\n</TABLES>"
        )
        parsed, meta = self._invoke_structured(
            schema=StructuredExtractionPayloadSchema,
            system_prompt=prompt,
            user_content=user_msg,
            prompt_version=version,
            heavy=True,
        )
        strict_payload = cast(StructuredExtractionPayloadSchema, parsed)
        return (
            ExtractionPayloadSchema(
                fields=strict_payload.fields,
                confidences=strict_payload.confidences.model_dump(),
            ),
            meta,
        )

    def repair(
        self,
        text: str,
        previous: ExtractionPayloadSchema,
        errors: list[str],
        tables: list[list[list[str]]] | None = None,
    ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
        template, version = load_prompt("repair_v1")
        prompt = template.format(
            errors="\n".join(errors),
            previous_json=previous.model_dump_json(indent=2),
        )
        user_msg = f"<DOCUMENT_TEXT>\n{text[:24000]}\n</DOCUMENT_TEXT>"
        parsed, meta = self._invoke_structured(
            schema=StructuredExtractionPayloadSchema,
            system_prompt=prompt,
            user_content=user_msg,
            prompt_version=version,
            heavy=True,
        )
        strict_payload = cast(StructuredExtractionPayloadSchema, parsed)
        return (
            ExtractionPayloadSchema(
                fields=strict_payload.fields,
                confidences=strict_payload.confidences.model_dump(),
            ),
            meta,
        )

    def choose_tool(self, question: str) -> AskToolChoice | None:
        prompt, version = load_prompt("ask_tool_v1")
        prompt = prompt.replace("{today}", datetime.now().strftime("%Y-%m-%d"))
        parsed, _ = self._invoke_structured(
            schema=AskToolChoice,
            system_prompt=prompt,
            user_content=question[:1000],
            prompt_version=version,
            heavy=False,
        )
        return cast(AskToolChoice, parsed) if parsed is not None else None

    def answer_question(self, question: str, context: str) -> tuple[str, LLMCallMeta]:
        prompt, version = load_prompt("ask_v2")
        model, model_name = self._build_chat_model(heavy=False)
        t0 = time.perf_counter()
        resp = self._invoke_with_retry(
            lambda: model.invoke(
                [
                    SystemMessage(content=prompt),
                    HumanMessage(content=f"Question: {question}\n\nEvidence:\n{context[:16000]}"),
                ]
            )
        )
        latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
        content = message_text(getattr(resp, "content", resp))
        usage = getattr(resp, "usage_metadata", None) or {}
        tokens_in = int(usage.get("input_tokens", len(question.split()) + len(context.split())))
        tokens_out = int(usage.get("output_tokens", len(content.split())))
        return content, LLMCallMeta(
            model=model_name,
            prompt_version=version,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=estimate_cost_usd(model_name, tokens_in, tokens_out),
            latency_ms=latency_ms,
        )


_llm_override: LLMProviderProtocol | None = None


def set_llm_override(provider: LLMProviderProtocol | None) -> None:
    """Inject a fake/scripted LLM provider in tests or benchmarks."""
    global _llm_override
    _llm_override = provider


def get_llm_provider(settings: Settings | None = None) -> LLMProviderProtocol:
    """Return configured LLM provider (or test override); fail loudly if API key is missing."""
    if _llm_override is not None:
        return _llm_override
    cfg = settings or get_settings()
    if cfg.llm_provider == "demo":
        return DemoLLMProvider()
    if cfg.llm_provider == "openai":
        if not cfg.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        return LangChainLLMProvider(cfg)
    if cfg.llm_provider == "anthropic":
        if not cfg.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic")
        return LangChainLLMProvider(cfg)
    if cfg.llm_provider == "gemini":
        if not cfg.google_api_key:
            raise ValueError("GOOGLE_API_KEY is required when LLM_PROVIDER=gemini")
        return LangChainLLMProvider(cfg)
    raise ValueError(f"Unsupported LLM_PROVIDER: {cfg.llm_provider}")
