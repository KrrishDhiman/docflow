"""Deterministic extraction validator, confidence calibration, and plain extraction runner."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from docflow.schemas.extraction import (
    ExtractionPayloadSchema,
    LLMCallMeta,
)
from docflow.services.llm import LLMProviderProtocol, get_llm_provider
from docflow.services.parser import ParsedDocument, match_field_bboxes

# Active ISO 4217 currency codes. A currency is valid if its code is on this list.
ISO_4217_CODES = frozenset(
    """
    AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN
    BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS
    GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KRW KWD
    KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN
    NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP
    SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND
    VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL
    """.split()
)

# Symbols and abbreviations printed on receipts that are not ISO codes.
CURRENCY_ALIASES = {
    "RM": "MYR",
    "RP": "IDR",
    "\u20ac": "EUR",
    "\u00a3": "GBP",
    "\u20b9": "INR",
    "\u00a5": "JPY",
}

# Values an LLM writes when it could not read a field. They are "missing", not real values.
PLACEHOLDER_TEXT = frozenset(
    {"unknown", "n/a", "na", "none", "null", "nil", "-", "--", "?", "unknown vendor", "not found"}
)
EPOCH_PLACEHOLDER_DATES = frozenset({"1970-01-01", "0000-00-00", "0001-01-01"})

AMOUNT_TOLERANCE_ABS = 0.50  # receipts round, discount and add service charges
AMOUNT_TOLERANCE_PCT = 0.01  # or 1%, for currencies with large numbers (IDR, JPY, ...)


def normalize_currency(raw: str) -> str:
    """'rm' -> 'MYR', ' usd ' -> 'USD'. Unknown strings are returned upper-cased and stripped."""
    code = raw.strip().upper()
    return CURRENCY_ALIASES.get(code, code)


def normalize_payload(payload: ExtractionPayloadSchema) -> ExtractionPayloadSchema:
    """Return the payload with the currency in canonical form (so RM and MYR group together)."""
    cur = normalize_currency(payload.fields.currency)
    if cur == payload.fields.currency:
        return payload
    return payload.model_copy(
        update={"fields": payload.fields.model_copy(update={"currency": cur})}
    )


def _is_placeholder(value: str) -> bool:
    return value.strip().lower() in PLACEHOLDER_TEXT


def _close(a: float, b: float) -> bool:
    """Amounts agree within 0.50 or 1%, whichever is larger."""
    return abs(a - b) <= max(AMOUNT_TOLERANCE_ABS, AMOUNT_TOLERANCE_PCT * max(abs(a), abs(b)))


def _latest_possible_today() -> date:
    """Today's date in the furthest-ahead time zone (UTC+14), so a receipt dated 'today'
    is never called future because of the server's clock."""
    return (datetime.now(UTC) + timedelta(hours=14)).date()


def validate_extraction(payload: ExtractionPayloadSchema) -> list[str]:
    """Run deterministic financial and format validation checks on LLM output."""
    errors: list[str] = []
    f = payload.fields

    if not f.vendor.strip() or _is_placeholder(f.vendor):
        errors.append("vendor is empty")
    if not f.invoice_number.strip() or _is_placeholder(f.invoice_number):
        errors.append("invoice_number is empty")

    date_text = f.date.strip()
    if not date_text or _is_placeholder(date_text) or date_text in EPOCH_PLACEHOLDER_DATES:
        errors.append("date is empty")
    else:
        try:
            parsed_date = datetime.strptime(date_text, "%Y-%m-%d").date()
        except ValueError:
            errors.append(f"date '{f.date}' is not valid YYYY-MM-DD")
        else:
            if parsed_date > _latest_possible_today():
                errors.append(f"date '{f.date}' is in the future")

    if normalize_currency(f.currency) not in ISO_4217_CODES:
        errors.append(f"unknown currency '{f.currency}'")

    if f.subtotal < 0 or f.tax < 0 or f.total < 0:
        errors.append("negative monetary amount detected")
    if f.total == 0:
        errors.append("total is zero or missing")

    if f.line_items:
        for idx, item in enumerate(f.line_items):
            if item.quantity > 0 and item.unit_price > 0:
                expected_amt = round(item.quantity * item.unit_price, 2)
                if not _close(expected_amt, item.amount):
                    errors.append(
                        f"line_item[{idx}] qty*unit_price ({expected_amt:.2f}) "
                        f"!= amount ({item.amount:.2f})"
                    )
        items_sum = round(sum(item.amount for item in f.line_items), 2)
        if not _close(items_sum, f.subtotal):
            errors.append(
                f"line items sum ({items_sum:.2f}) does not match subtotal ({f.subtotal:.2f})"
            )

    expected_total = round(f.subtotal + f.tax, 2)
    if not _close(expected_total, f.total):
        errors.append(f"subtotal + tax ({expected_total:.2f}) does not equal total ({f.total:.2f})")

    return errors


def _same_vendor(a: str, b: str) -> bool:
    na = " ".join(re.sub(r"[^a-z0-9 ]", " ", a.lower()).split())
    nb = " ".join(re.sub(r"[^a-z0-9 ]", " ", b.lower()).split())
    if not na or not nb:
        return na == nb
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.8


def compare_reads(a: ExtractionPayloadSchema, b: ExtractionPayloadSchema) -> list[str]:
    """Names of the key fields on which two independent reads of one document disagree."""
    fa, fb = a.fields, b.fields
    out: list[str] = []
    if not _same_vendor(fa.vendor, fb.vendor):
        out.append("vendor")
    if fa.date.strip() != fb.date.strip():
        out.append("date")
    if not _close(fa.total, fb.total):
        out.append("total")
    if normalize_currency(fa.currency) != normalize_currency(fb.currency):
        out.append("currency")
    if fa.invoice_number.strip().upper() != fb.invoice_number.strip().upper():
        out.append("invoice_number")
    return out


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
        elif "total is zero" in lower:
            conf["total"] = min(conf["total"], 0.30)
        elif "does not equal total" in lower:
            conf["total"] = min(conf["total"], 0.50)
        elif "subtotal" in lower or "line_item" in lower:
            # Line items are the least reliable part of a receipt (discounts, service charges,
            # rounding). They say little about the printed total, so only subtotal is doubted.
            conf["subtotal"] = min(conf["subtotal"], 0.55)
        elif "total" in lower:
            conf["total"] = min(conf["total"], 0.50)

    return conf


# The fields a person must be able to trust before a document is approved without review.
# This is a business rule (what is needed to record an expense), not something fitted to data.
# An invoice number is required for invoices only; receipts do not have one.
REQUIRED_FIELDS = ("vendor", "date", "total")
REQUIRED_FIELDS_INVOICE = (*REQUIRED_FIELDS, "invoice_number")


def is_line_item_error(err: str) -> bool:
    lower = err.lower()
    return "line items sum" in lower or "line_item[" in lower


def _blocking_errors(doc_type: str, errors: list[str]) -> list[str]:
    """Validation errors that stop auto-approval.

    Shown to the reviewer but never blocking: currency problems (the receipt often does not
    print one) and line-item arithmetic (items vs subtotal; on real receipts these were wrong
    far more often than the printed total was). A missing invoice number blocks only invoices.
    Every other error, including 'subtotal + tax does not equal total', still blocks.
    """
    out = []
    for err in errors:
        lower = err.lower()
        if "currency" in lower or is_line_item_error(err):
            continue
        if "invoice_number" in lower and doc_type != "invoice":
            continue
        out.append(err)
    return out


def should_auto_approve(
    *,
    doc_type: str,
    validation_errors: list[str],
    confidences: dict[str, float],
    threshold: float,
) -> bool:
    """Approve without review only if the fields that matter are confident and checks pass.

    Needs: invoice or receipt; no blocking validation error; and confidence >= threshold on
    vendor, date and total (plus invoice_number for invoices). Confidence on currency,
    subtotal, tax and line items is shown but does not decide approval.
    """
    if doc_type not in ("invoice", "receipt"):
        return False
    if _blocking_errors(doc_type, validation_errors):
        return False
    required = REQUIRED_FIELDS_INVOICE if doc_type == "invoice" else REQUIRED_FIELDS
    return all(confidences.get(k, 0.0) >= threshold for k in required)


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
    # Logged for analysis: which reader produced the answer, what the OCR-text read said,
    # and where the picture read and the text read disagreed.
    read_mode: str = "text"
    text_read: dict[str, object] | None = None
    disagreements: list[str] = field(default_factory=list)


def extract_invoice_plain(
    parsed: ParsedDocument,
    *,
    llm: LLMProviderProtocol | None = None,
    auto_approve_threshold: float = 0.85,
    max_repairs: int = 2,
    doc_cost_cap_usd: float = 0.50,
    enable_repair: bool = True,
    images: list[bytes] | None = None,
) -> PlainExtractionOutcome:
    """Phase 4 plain-function extraction (classify -> extract -> validate -> repair -> route)."""
    provider = llm or get_llm_provider()
    tables = [t for p in parsed.pages for t in p.tables]

    total_tokens_in = 0
    total_tokens_out = 0
    total_cost = 0.0
    total_latency = 0

    image_mode = bool(images) and hasattr(provider, "extract_from_images")
    if image_mode:
        cls_res, cls_meta = provider.classify_from_images(images, parsed.full_text)  # type: ignore[attr-defined]
    else:
        cls_res, cls_meta = provider.classify(parsed.full_text)
    _accumulate(cls_meta)
    total_tokens_in += cls_meta.tokens_in
    total_tokens_out += cls_meta.tokens_out
    total_cost += cls_meta.cost_usd
    total_latency += cls_meta.latency_ms

    text_read: dict[str, object] | None = None
    disagreements: list[str] = []
    payload, ext_meta = provider.extract(parsed.full_text, tables=tables)
    payload = normalize_payload(payload)
    total_tokens_in += ext_meta.tokens_in
    total_tokens_out += ext_meta.tokens_out
    total_cost += ext_meta.cost_usd
    total_latency += ext_meta.latency_ms
    if image_mode:
        # Second, independent read straight from the picture. For now the picture read is
        # the answer even when the two reads disagree; the disagreement is only logged.
        text_payload = payload
        payload, img_meta = provider.extract_from_images(  # type: ignore[attr-defined]
            images, parsed.full_text, tables=tables
        )
        payload = normalize_payload(payload)
        disagreements = compare_reads(text_payload, payload)
        text_read = {
            "fields": text_payload.fields.model_dump(),
            "confidences": dict(text_payload.confidences),
        }
        total_tokens_in += img_meta.tokens_in
        total_tokens_out += img_meta.tokens_out
        total_cost += img_meta.cost_usd
        total_latency += img_meta.latency_ms
        ext_meta = img_meta

    errors = validate_extraction(payload)
    repairs = 0
    can_repair = enable_repair and not image_mode  # text-only repair would undo the picture read
    while can_repair and errors and repairs < max_repairs and total_cost < doc_cost_cap_usd:
        repairs += 1
        payload, rep_meta = provider.repair(parsed.full_text, payload, errors, tables=tables)
        payload = normalize_payload(payload)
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
        read_mode="image" if image_mode else "text",
        text_read=text_read,
        disagreements=disagreements,
    )


def _accumulate(_meta: LLMCallMeta) -> None:
    return None
