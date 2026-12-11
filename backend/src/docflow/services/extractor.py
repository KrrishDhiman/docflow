"""Deterministic extraction validator, confidence calibration, and plain extraction runner."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from docflow.schemas.extraction import (
    ExtractionPayloadSchema,
    LLMCallMeta,
)
from docflow.services.llm import LLMProviderProtocol, get_llm_provider
from docflow.services.parser import ParsedDocument, match_field_bboxes

KNOWN_CURRENCIES = {
    "USD",
    "EUR",
    "GBP",
    "INR",
    "CAD",
    "AUD",
    "JPY",
    "SGD",
    "AED",
    "CHF",
}


def validate_extraction(payload: ExtractionPayloadSchema) -> list[str]:
    """Run deterministic financial and format validation checks on LLM output."""
    errors: list[str] = []
    f = payload.fields

    if not f.vendor.strip():
        errors.append("vendor is empty")
    if not f.invoice_number.strip():
        errors.append("invoice_number is empty")

    if not f.date.strip():
        errors.append("date is empty")
    else:
        try:
            datetime.strptime(f.date.strip(), "%Y-%m-%d")
        except ValueError:
            errors.append(f"date '{f.date}' is not valid YYYY-MM-DD")

    if f.currency.upper().strip() not in KNOWN_CURRENCIES:
        errors.append(f"unknown currency '{f.currency}'")

    if f.subtotal < 0 or f.tax < 0 or f.total < 0:
        errors.append("negative monetary amount detected")

    if f.line_items:
        for idx, item in enumerate(f.line_items):
            if item.quantity > 0 and item.unit_price > 0:
                expected_amt = round(item.quantity * item.unit_price, 2)
                if abs(expected_amt - item.amount) > 0.02:
                    errors.append(
                        f"line_item[{idx}] qty*unit_price ({expected_amt:.2f}) "
                        f"!= amount ({item.amount:.2f})"
                    )
        items_sum = round(sum(item.amount for item in f.line_items), 2)
        if abs(items_sum - f.subtotal) > 0.02:
            errors.append(
                f"line items sum ({items_sum:.2f}) does not match subtotal ({f.subtotal:.2f})"
            )

    expected_total = round(f.subtotal + f.tax, 2)
    if abs(expected_total - f.total) > 0.02:
        errors.append(f"subtotal + tax ({expected_total:.2f}) does not equal total ({f.total:.2f})")

    return errors


def calibrate_confidences(
    payload: ExtractionPayloadSchema,
    validation_errors: list[str],
    *,
    any_scanned: bool = False,
) -> dict[str, float]:
    """Adjust model-reported confidences using deterministic validation and scan signals."""
    conf = {k: round(max(0.0, min(1.0, float(v))), 3) for k, v in payload.confidences.items()}
    for required_key in (
        "vendor",
        "invoice_number",
        "date",
        "currency",
        "subtotal",
        "tax",
        "total",
    ):
        conf.setdefault(required_key, 0.85)

    if any_scanned:
        for k in conf:
            conf[k] = round(max(0.0, conf[k] - 0.04), 3)

    for err in validation_errors:
        lower = err.lower()
        if "vendor" in lower:
            conf["vendor"] = min(conf["vendor"], 0.45)
        elif "invoice_number" in lower:
            conf["invoice_number"] = min(conf["invoice_number"], 0.45)
        elif "date" in lower:
            conf["date"] = min(conf["date"], 0.45)
        elif "currency" in lower:
            conf["currency"] = min(conf["currency"], 0.50)
        elif "does not equal total" in lower:
            conf["total"] = min(conf["total"], 0.50)
        elif "subtotal" in lower or "line_item" in lower:
            conf["subtotal"] = min(conf["subtotal"], 0.55)
            conf["total"] = min(conf["total"], 0.60)
        elif "total" in lower:
            conf["total"] = min(conf["total"], 0.50)

    return conf


def should_auto_approve(
    *,
    doc_type: str,
    validation_errors: list[str],
    confidences: dict[str, float],
    threshold: float,
) -> bool:
    """Route to auto-approved only when all checks pass and min confidence clears threshold."""
    if validation_errors:
        return False
    if doc_type not in ("invoice", "receipt"):
        return False
    if not confidences:
        return False
    return min(confidences.values()) >= threshold


@dataclass(slots=True)
class PlainExtractionOutcome:
    doc_type: str
    payload: ExtractionPayloadSchema
    confidences: dict[str, float]
    validation_errors: list[str]
    status: str  # "approved" | "needs_review"
    repair_attempts: int
    field_bboxes: dict[str, dict[str, object]]
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int
    model: str
    prompt_version: str


def extract_invoice_plain(
    parsed: ParsedDocument,
    *,
    llm: LLMProviderProtocol | None = None,
    auto_approve_threshold: float = 0.85,
    max_repairs: int = 2,
    doc_cost_cap_usd: float = 0.50,
    enable_repair: bool = True,
) -> PlainExtractionOutcome:
    """Phase 4 plain-function extraction (classify -> extract -> validate -> repair -> route)."""
    provider = llm or get_llm_provider()
    tables = [t for p in parsed.pages for t in p.tables]

    total_tokens_in = 0
    total_tokens_out = 0
    total_cost = 0.0
    total_latency = 0

    cls_res, cls_meta = provider.classify(parsed.full_text)
    _accumulate(cls_meta)
    total_tokens_in += cls_meta.tokens_in
    total_tokens_out += cls_meta.tokens_out
    total_cost += cls_meta.cost_usd
    total_latency += cls_meta.latency_ms

    payload, ext_meta = provider.extract(parsed.full_text, tables=tables)
    total_tokens_in += ext_meta.tokens_in
    total_tokens_out += ext_meta.tokens_out
    total_cost += ext_meta.cost_usd
    total_latency += ext_meta.latency_ms

    errors = validate_extraction(payload)
    repairs = 0
    while enable_repair and errors and repairs < max_repairs and total_cost < doc_cost_cap_usd:
        repairs += 1
        payload, rep_meta = provider.repair(parsed.full_text, payload, errors, tables=tables)
        total_tokens_in += rep_meta.tokens_in
        total_tokens_out += rep_meta.tokens_out
        total_cost += rep_meta.cost_usd
        total_latency += rep_meta.latency_ms
        errors = validate_extraction(payload)

    confidences = calibrate_confidences(payload, errors, any_scanned=parsed.any_scanned)
    approved = should_auto_approve(
        doc_type=cls_res.doc_type,
        validation_errors=errors,
        confidences=confidences,
        threshold=auto_approve_threshold,
    )
    bboxes = match_field_bboxes(parsed, payload.fields.model_dump())

    return PlainExtractionOutcome(
        doc_type=cls_res.doc_type,
        payload=payload,
        confidences=confidences,
        validation_errors=errors,
        status="approved" if approved else "needs_review",
        repair_attempts=repairs,
        field_bboxes=bboxes,
        tokens_in=total_tokens_in,
        tokens_out=total_tokens_out,
        cost_usd=round(total_cost, 6),
        latency_ms=total_latency,
        model=ext_meta.model,
        prompt_version=ext_meta.prompt_version,
    )


def _accumulate(_meta: LLMCallMeta) -> None:
    return None
