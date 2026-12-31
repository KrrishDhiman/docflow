"""Picture-reading mode: two reads, the picture read wins, disagreements are logged."""

from __future__ import annotations

import io

from PIL import Image

from docflow.schemas.extraction import (
    ExtractionFieldsSchema,
    ExtractionPayloadSchema,
    LLMCallMeta,
)
from docflow.services.extractor import compare_reads, extract_invoice_plain
from docflow.services.llm import DemoLLMProvider
from docflow.services.parser import ParsedDocument, ParsedPage, render_page_images


def _payload(**kw: object) -> ExtractionPayloadSchema:
    base: dict[str, object] = {
        "vendor": "ACME SDN BHD",
        "invoice_number": "INV-1",
        "date": "2018-02-05",
        "currency": "MYR",
        "total": 22.5,
    }
    base.update(kw)
    return ExtractionPayloadSchema(
        fields=ExtractionFieldsSchema(**base),  # type: ignore[arg-type]
        confidences={"vendor": 0.9, "date": 0.9, "total": 0.9, "currency": 0.9},
    )


def _meta(version: str) -> LLMCallMeta:
    return LLMCallMeta(model="fake", prompt_version=version)


def _doc(text: str = "ACME SDN BHD total 22.5") -> ParsedDocument:
    page = ParsedPage(
        page_number=1,
        text=text,
        tables=[],
        is_scanned=True,
        ocr_used=True,
        width=100.0,
        height=100.0,
        words=[],
    )
    return ParsedDocument(
        pages=[page], full_text=text, page_count=1, any_scanned=True, ocr_used=True
    )


def test_compare_reads_agree() -> None:
    assert (
        compare_reads(_payload(), _payload(vendor="Acme Sdn. Bhd.", invoice_number="inv-1")) == []
    )


def test_compare_reads_names_each_difference() -> None:
    other = _payload(date="2018-02-08", total=30.0, currency="USD", vendor="Other Shop")
    assert compare_reads(_payload(), other) == ["vendor", "date", "total", "currency"]


def test_compare_reads_small_total_gap_is_not_a_disagreement() -> None:
    assert compare_reads(_payload(total=22.5), _payload(total=22.7)) == []


class _TwoReaders(DemoLLMProvider):
    """Text read says date ...08 (bad OCR); picture read says ...05."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[str] = []

    def classify(self, text: str):  # type: ignore[no-untyped-def]
        self.calls.append("classify")
        return super().classify(text)

    def classify_from_images(self, images, text):  # type: ignore[no-untyped-def]
        self.calls.append("classify_image")
        return super().classify(text)

    def extract(self, text, tables=None):  # type: ignore[no-untyped-def]
        self.calls.append("extract")
        return _payload(date="2018-02-08"), _meta("text")

    def extract_from_images(self, images, text, tables=None):  # type: ignore[no-untyped-def]
        self.calls.append("extract_image")
        return _payload(), _meta("image")

    def repair(self, *a, **k):  # type: ignore[no-untyped-def]
        self.calls.append("repair")
        return super().repair(*a, **k)


def test_image_mode_keeps_picture_read_and_logs_disagreement() -> None:
    llm = _TwoReaders()
    res = extract_invoice_plain(_doc(), llm=llm, images=[b"x"])
    assert res.read_mode == "image"
    assert res.payload.fields.date == "2018-02-05"  # picture read wins
    assert res.disagreements == ["date"]
    assert res.text_read is not None
    assert res.text_read["fields"]["date"] == "2018-02-08"  # type: ignore[index]
    assert res.prompt_version == "image"
    assert "repair" not in llm.calls
    assert llm.calls == ["classify_image", "extract", "extract_image"]


def test_text_mode_is_unchanged_without_images() -> None:
    llm = _TwoReaders()
    res = extract_invoice_plain(_doc(), llm=llm)
    assert res.read_mode == "text"
    assert res.text_read is None
    assert res.disagreements == []
    assert res.payload.fields.date == "2018-02-08"
    assert "extract_image" not in llm.calls


def test_render_page_images_shrinks_and_returns_jpeg() -> None:
    buf = io.BytesIO()
    Image.new("RGB", (3200, 1000), "white").save(buf, format="PNG")
    pages = render_page_images(buf.getvalue(), "image/png", max_side=1600)
    assert len(pages) == 1
    img = Image.open(io.BytesIO(pages[0]))
    assert img.format == "JPEG"
    assert max(img.size) == 1600


def test_render_page_images_pdf_respects_max_pages() -> None:
    import pymupdf

    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    for _ in range(4):
        doc.new_page().insert_text((72, 72), "hello")
    data = doc.tobytes()  # type: ignore[no-untyped-call]
    pages = render_page_images(data, "application/pdf", max_pages=2)
    assert len(pages) == 2
