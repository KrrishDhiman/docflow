"""Unit tests for security, MIME sniffing, validation, repair, and SQL safety."""

from __future__ import annotations

import time
import uuid

import pytest

from docflow.core.config import Settings
from docflow.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_api_key,
    hash_password,
    sign_webhook_payload,
    verify_password,
    verify_webhook_signature,
)
from docflow.schemas.extraction import (
    ClassificationSchema,
    ExtractionFieldsSchema,
    ExtractionPayloadSchema,
    LineItemSchema,
    LLMCallMeta,
)
from docflow.services.ask import classify_ask_route, validate_readonly_sql
from docflow.services.extractor import (
    calibrate_confidences,
    extract_invoice_plain,
    should_auto_approve,
    validate_extraction,
)
from docflow.services.llm import DemoLLMProvider
from docflow.services.parser import ParsedDocument, ParsedPage
from docflow.services.storage import sanitize_filename, sniff_mime_type


def test_password_hashing_argon2() -> None:
    hashed = hash_password("Sup3rS3cret!")
    assert hashed.startswith("$argon2")
    assert verify_password("Sup3rS3cret!", hashed) is True
    assert verify_password("wrong", hashed) is False
    assert verify_password("anything", None) is False


def test_jwt_access_and_refresh_roundtrip() -> None:
    settings = Settings(jwt_secret_key="test-secret-key-at-least-32-bytes-long")
    uid = uuid.uuid4()
    tid = uuid.uuid4()
    access = create_access_token(
        user_id=uid, tenant_id=tid, role="owner", email="a@b.com", settings=settings
    )
    refresh = create_refresh_token(user_id=uid, tenant_id=tid, settings=settings)

    acc_claims = decode_token(access, settings)
    ref_claims = decode_token(refresh, settings)
    assert acc_claims["type"] == "access"
    assert acc_claims["sub"] == str(uid)
    assert acc_claims["tid"] == str(tid)
    assert ref_claims["type"] == "refresh"


def test_api_key_and_webhook_hmac() -> None:
    raw, prefix, key_hash = generate_api_key()
    assert raw.startswith("df_live_")
    assert raw.startswith(prefix)
    assert len(key_hash) == 64

    secret = "whsec_test_123456"
    ts = int(time.time())
    body = b'{"event_type":"document.approved"}'
    sig = sign_webhook_payload(secret, ts, body)
    assert verify_webhook_signature(secret, ts, body, sig) is True
    assert verify_webhook_signature(secret, ts, b'{"tampered":true}', sig) is False


def test_mime_sniffing_and_filename_sanitization() -> None:
    assert sniff_mime_type(b"%PDF-1.4\n...") == "application/pdf"
    assert sniff_mime_type(b"\x89PNG\r\n\x1a\n...") == "image/png"
    assert sniff_mime_type(b"\xff\xd8\xff\xe0...") == "image/jpeg"
    assert sniff_mime_type(b"RIFF1234WEBP") == "image/webp"
    assert sniff_mime_type(b"<html><script>alert(1)</script></html>") is None
    assert sanitize_filename("../../evil/inv#1.pdf") == "inv_1.pdf"


def test_validation_and_repair_loop() -> None:
    broken = ExtractionPayloadSchema(
        fields=ExtractionFieldsSchema(
            vendor="Acme Paint Co",
            invoice_number="INV-2043",
            date="2026-03-14",
            currency="USD",
            subtotal=100.0,
            tax=10.0,
            total=999.0,  # deliberately wrong
            line_items=[
                LineItemSchema(description="Primer", quantity=2, unit_price=50.0, amount=100.0)
            ],
        ),
        confidences={"vendor": 0.95, "total": 0.92},
    )
    errs = validate_extraction(broken)
    assert any("subtotal + tax" in e for e in errs)

    confs = calibrate_confidences(broken, errs)
    assert confs["total"] <= 0.50
    assert not should_auto_approve(
        doc_type="invoice", validation_errors=errs, confidences=confs, threshold=0.85
    )

    class BrokenThenFixedLLM:
        def __init__(self) -> None:
            self.repairs = 0

        def classify(self, _text: str) -> tuple[ClassificationSchema, LLMCallMeta]:
            return ClassificationSchema(doc_type="invoice", confidence=0.95), LLMCallMeta(
                model="fake", prompt_version="v1"
            )

        def extract(
            self, _text: str, tables: list[list[list[str]]] | None = None
        ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
            return broken, LLMCallMeta(model="fake", prompt_version="v1")

        def repair(
            self,
            _text: str,
            previous: ExtractionPayloadSchema,
            _errors: list[str],
            tables: list[list[list[str]]] | None = None,
        ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
            self.repairs += 1
            fixed = previous.model_copy(deep=True)
            fixed.fields.total = 110.0
            fixed.confidences["total"] = 0.91
            return fixed, LLMCallMeta(model="fake", prompt_version="v1")

        def answer_question(self, _q: str, _c: str) -> tuple[str, LLMCallMeta]:
            return "ok", LLMCallMeta(model="fake", prompt_version="v1")

    parsed = ParsedDocument(
        pages=[ParsedPage(page_number=1, width=600, height=800, text="Acme Paint Co")],
        full_text="Acme Paint Co",
        page_count=1,
        any_scanned=False,
        ocr_used=False,
    )
    fake = BrokenThenFixedLLM()
    outcome = extract_invoice_plain(parsed, llm=fake)  # type: ignore[arg-type]
    assert fake.repairs == 1
    assert outcome.repair_attempts == 1
    assert outcome.validation_errors == []
    assert outcome.status == "approved"


def test_sql_readonly_guardrails() -> None:
    assert validate_readonly_sql("SELECT COUNT(*) FROM extractions;") == (
        "SELECT COUNT(*) FROM extractions"
    )
    for bad in (
        "DELETE FROM extractions",
        "SELECT * FROM documents; DROP TABLE documents",
        "SELECT * FROM documents -- comment",
        "SELECT * FROM pg_shadow",
        "INSERT INTO tenants VALUES ('1', 'x')",
    ):
        with pytest.raises(ValueError):
            validate_readonly_sql(bad)

    assert classify_ask_route("How much did we pay Acme in March?") == "sql"
    assert classify_ask_route("Which invoice mentions industrial paint?") == "vector_search"


def test_repair_does_not_overwrite_printed_discrepancy() -> None:
    """A bill with one 200 line item and printed total 950 must stay 950 and go to needs_review."""
    text = (
        "Vendor: Northstar Logistics\n"
        "Invoice Number: INV-9910\n"
        "Invoice Date: 2026-04-01\n"
        "Currency: USD\n"
        "Freight Handling 1 $200.00 $200.00\n"
        "Subtotal: $200.00\n"
        "Tax: $0.00\n"
        "Total: $950.00\n"
    )
    parsed = ParsedDocument(
        pages=[ParsedPage(page_number=1, width=600, height=800, text=text)],
        full_text=text,
        page_count=1,
        any_scanned=False,
        ocr_used=False,
    )
    outcome = extract_invoice_plain(parsed)
    assert outcome.payload.fields.line_items[0].amount == 200.0
    assert outcome.payload.fields.subtotal == 200.0
    assert outcome.payload.fields.total == 950.0
    assert outcome.status == "needs_review"
    assert len(outcome.validation_errors) >= 1

    # Also without an explicit Subtotal line printed
    text_no_sub = (
        "Vendor: Northstar Logistics\n"
        "Invoice Number: INV-9911\n"
        "Invoice Date: 2026-04-01\n"
        "Currency: USD\n"
        "Freight Handling 1 $200.00 $200.00\n"
        "Total: $950.00\n"
    )
    parsed2 = ParsedDocument(
        pages=[ParsedPage(page_number=1, width=600, height=800, text=text_no_sub)],
        full_text=text_no_sub,
        page_count=1,
        any_scanned=False,
        ocr_used=False,
    )
    outcome2 = extract_invoice_plain(parsed2)
    assert outcome2.payload.fields.total == 950.0
    assert outcome2.status == "needs_review"
    assert len(outcome2.validation_errors) >= 1


@pytest.mark.parametrize("label", ["Sub-total", "Sub total", "Subtotal"])
def test_subtotal_label_is_not_read_as_total(label: str) -> None:
    text = f"Vendor: Acme\n{label}: 240.00\nGST/Tax: 24.00\nGrand Total: 264.00\n"
    fields = DemoLLMProvider().extract(text)[0].fields
    assert (fields.subtotal, fields.total) == (240.0, 264.0)


def test_message_text_drops_gemini_thought_signature_blocks() -> None:
    from docflow.services.llm import message_text

    blocks = [
        {"type": "text", "text": "Your total is USD 99.00.", "extras": {"signature": "abc=="}},
    ]
    assert message_text(blocks) == "Your total is USD 99.00."
    assert message_text("plain") == "plain"


def _payload(**over: object) -> ExtractionPayloadSchema:
    base: dict[str, object] = {
        "vendor": "Acme Sdn Bhd",
        "invoice_number": "INV-1",
        "date": "2018-03-20",
        "currency": "MYR",
        "subtotal": 10.0,
        "tax": 0.0,
        "total": 10.0,
    }
    base.update(over)
    return ExtractionPayloadSchema(fields=ExtractionFieldsSchema(**base), confidences={})  # type: ignore[arg-type]


def test_any_iso_currency_is_valid_and_aliases_are_mapped() -> None:
    from docflow.services.extractor import normalize_currency, normalize_payload

    assert validate_extraction(_payload(currency="MYR")) == []
    assert validate_extraction(_payload(currency="RM")) == []
    assert normalize_currency("rm") == "MYR" and normalize_currency("Rp") == "IDR"
    assert normalize_payload(_payload(currency="RM")).fields.currency == "MYR"
    assert any("unknown currency" in e for e in validate_extraction(_payload(currency="XYZ")))
    assert any("unknown currency" in e for e in validate_extraction(_payload(currency="")))


def test_rounding_is_tolerated_but_real_mismatches_are_not() -> None:
    assert validate_extraction(_payload(subtotal=10.0, tax=0.0, total=10.40)) == []  # rounding
    big = _payload(currency="IDR", subtotal=60000.0, tax=0.0, total=60500.0)
    assert validate_extraction(big) == []  # within 1%
    bad = validate_extraction(_payload(subtotal=10.0, tax=0.0, total=12.0))
    assert any("does not equal total" in e for e in bad)


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("vendor", "Unknown", "vendor is empty"),
        ("invoice_number", "N/A", "invoice_number is empty"),
        ("date", "1970-01-01", "date is empty"),
        ("date", "N/A", "date is empty"),
        ("total", 0.0, "total is zero or missing"),
    ],
)
def test_placeholder_values_are_errors(field: str, value: object, expected: str) -> None:
    kwargs: dict[str, object] = {field: value}
    if field == "total":
        kwargs.update(subtotal=0.0)
    assert expected in validate_extraction(_payload(**kwargs))


def test_future_dates_are_rejected_but_today_is_fine() -> None:
    from datetime import UTC, datetime, timedelta

    today = datetime.now(UTC).date().isoformat()
    tomorrow_plus = (datetime.now(UTC) + timedelta(days=3)).date().isoformat()
    assert validate_extraction(_payload(date=today)) == []
    assert any("in the future" in e for e in validate_extraction(_payload(date=tomorrow_plus)))
    assert any("in the future" in e for e in validate_extraction(_payload(date="2078-02-09")))


def _gate(doc_type: str, errors: list[str], **conf: float) -> bool:
    base = {"vendor": 0.9, "date": 0.9, "total": 0.9, "invoice_number": 0.9}
    base.update(conf)
    return should_auto_approve(
        doc_type=doc_type, validation_errors=errors, confidences=base, threshold=0.85
    )


def test_gate_looks_only_at_the_fields_that_matter() -> None:
    # low currency / subtotal / tax / line_items confidence does not block
    assert _gate("receipt", [], currency=0.3, subtotal=0.0, tax=0.0, line_items=0.1)
    # but low vendor, date or total does
    assert not _gate("receipt", [], vendor=0.8)
    assert not _gate("receipt", [], date=0.0)
    assert not _gate("receipt", [], total=0.5)


def test_gate_invoice_number_is_needed_for_invoices_only() -> None:
    assert _gate("receipt", ["invoice_number is empty"], invoice_number=0.0)
    assert not _gate("invoice", ["invoice_number is empty"], invoice_number=0.0)
    assert not _gate("invoice", [], invoice_number=0.5)


def test_gate_currency_error_is_shown_but_does_not_block() -> None:
    assert _gate("receipt", ["unknown currency ''"], currency=0.0)


def test_gate_total_math_and_other_errors_still_block() -> None:
    assert not _gate("receipt", ["subtotal + tax (49.00) does not equal total (53.00)"])
    assert not _gate("receipt", ["date '2078-01-01' is in the future"])
    assert not _gate("receipt", ["total is zero or missing"])


def test_gate_line_item_arithmetic_is_shown_but_does_not_block() -> None:
    assert _gate("receipt", ["line items sum (109.90) does not match subtotal (103.71)"])
    assert _gate("receipt", ["line_item[0] qty*unit_price (18.87) != amount (20.00)"])


def test_line_item_errors_do_not_cut_total_confidence() -> None:
    p = ExtractionPayloadSchema(
        fields=ExtractionFieldsSchema(vendor="Shop", date="2018-01-01", total=20.0, currency="MYR"),
        confidences={"vendor": 0.95, "date": 0.95, "total": 0.95},
    )
    confs = calibrate_confidences(p, ["line items sum (20.00) does not match subtotal (18.87)"])
    assert confs["total"] == 0.95
    assert confs["subtotal"] <= 0.55


def test_gate_other_document_types_never_auto_approve() -> None:
    assert not _gate("other", [])
    assert not should_auto_approve(
        doc_type="receipt", validation_errors=[], confidences={}, threshold=0.85
    )
