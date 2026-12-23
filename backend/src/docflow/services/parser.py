"""PDF and image parsing with PyMuPDF, pdfplumber, scan detection, and Tesseract OCR fallback."""

from __future__ import annotations

import io
import shutil
from dataclasses import dataclass, field
from typing import Any

import pdfplumber
import pymupdf
import pytesseract
from PIL import Image, ImageOps


@dataclass(frozen=True, slots=True)
class WordBox:
    """Single word token with normalized [x0, y0, x1, y1] coordinates in 0..1."""

    text: str
    page: int
    bbox: list[float]


@dataclass(slots=True)
class ParsedPage:
    """Extracted text, normalized bounding boxes, and rendered PNG preview for one page."""

    page_number: int
    width: float
    height: float
    text: str
    words: list[WordBox] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    is_scanned: bool = False
    ocr_used: bool = False
    preview_png: bytes = b""


@dataclass(slots=True)
class ParsedDocument:
    """Complete parsed representation of a PDF or image document."""

    pages: list[ParsedPage]
    full_text: str
    page_count: int
    any_scanned: bool
    ocr_used: bool


@dataclass(frozen=True, slots=True)
class TextChunk:
    """Chunk ready for embedding and full-text indexing."""

    chunk_index: int
    page: int
    text: str
    bbox: dict[str, Any]


def tesseract_available() -> bool:
    """Check whether the tesseract binary is available on PATH."""
    return shutil.which("tesseract") is not None


def render_page_images(
    data: bytes, mime_type: str, *, max_pages: int = 2, max_side: int = 1600
) -> list[bytes]:
    """Page pictures (JPEG bytes, longest side <= max_side) to show a vision model.

    Photos are rotated upright using their EXIF tag. PDFs are rendered page by page.
    """
    out: list[bytes] = []

    def _encode(img: Image.Image) -> bytes:
        img = img.convert("RGB")
        scale = max_side / max(img.size)
        if scale < 1:
            img = img.resize((round(img.width * scale), round(img.height * scale)))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        return buf.getvalue()

    if mime_type == "application/pdf":
        open_pdf: Any = pymupdf.open
        doc: Any = open_pdf(stream=data, filetype="pdf")
        try:
            for page_index in range(min(max_pages, doc.page_count)):
                pix = doc[page_index].get_pixmap(dpi=150)
                out.append(_encode(Image.open(io.BytesIO(pix.tobytes("png")))))
        finally:
            doc.close()
    else:
        out.append(_encode(ImageOps.exif_transpose(Image.open(io.BytesIO(data)))))
    return out


def _normalize_bbox(x0: float, y0: float, x1: float, y1: float, w: float, h: float) -> list[float]:
    if w <= 0 or h <= 0:
        return [0.0, 0.0, 0.0, 0.0]
    return [
        round(max(0.0, min(1.0, x0 / w)), 4),
        round(max(0.0, min(1.0, y0 / h)), 4),
        round(max(0.0, min(1.0, x1 / w)), 4),
        round(max(0.0, min(1.0, y1 / h)), 4),
    ]


def _ocr_image(image: Image.Image, page_number: int) -> tuple[str, list[WordBox]]:
    """Run Tesseract OCR on a PIL image and return (text, normalized WordBoxes)."""
    gray = ImageOps.grayscale(image)
    w, h = gray.size
    if not tesseract_available():
        return "", []

    data: dict[str, list[Any]] = pytesseract.image_to_data(
        gray, output_type=pytesseract.Output.DICT
    )
    words: list[WordBox] = []
    lines: dict[tuple[int, int, int], list[str]] = {}
    n = len(data.get("text", []))
    for i in range(n):
        token = str(data["text"][i]).strip()
        if not token:
            continue
        left = float(data["left"][i])
        top = float(data["top"][i])
        width = float(data["width"][i])
        height = float(data["height"][i])
        bbox = _normalize_bbox(left, top, left + width, top + height, float(w), float(h))
        words.append(WordBox(text=token, page=page_number, bbox=bbox))
        key = (
            int(data.get("block_num", [0])[i]),
            int(data.get("par_num", [0])[i]),
            int(data.get("line_num", [0])[i]),
        )
        lines.setdefault(key, []).append(token)

    text = "\n".join(" ".join(tokens) for tokens in lines.values())
    if not text and words:
        text = " ".join(word.text for word in words)
    return text, words


def parse_document_bytes(
    data: bytes,
    mime_type: str,
    *,
    render_previews: bool = True,
    use_ocr: bool = True,
    scan_char_threshold: int = 25,
) -> ParsedDocument:
    """Parse PDF or image bytes into pages with text, tables, normalized bboxes, and previews."""
    pages: list[ParsedPage] = []

    if mime_type == "application/pdf":
        open_pdf: Any = pymupdf.open
        doc: Any = open_pdf(stream=data, filetype="pdf")
        plumber_tables_by_page: dict[int, list[list[list[str]]]] = {}
        try:
            with pdfplumber.open(io.BytesIO(data)) as plumber_doc:
                for p_idx, p_page in enumerate(plumber_doc.pages, start=1):
                    extracted = p_page.extract_tables() or []
                    cleaned_tables = [
                        [[cell or "" for cell in row] for row in table] for table in extracted
                    ]
                    if cleaned_tables:
                        plumber_tables_by_page[p_idx] = cleaned_tables
        except Exception:
            plumber_tables_by_page = {}

        for page_index in range(len(doc)):
            idx = page_index + 1
            page = doc[page_index]
            rect = page.rect
            width = float(rect.width)
            height = float(rect.height)
            raw_words = page.get_text("words")
            words = [
                WordBox(
                    text=str(w[4]),
                    page=idx,
                    bbox=_normalize_bbox(
                        float(w[0]), float(w[1]), float(w[2]), float(w[3]), width, height
                    ),
                )
                for w in raw_words
                if str(w[4]).strip()
            ]
            text = page.get_text("text").strip()
            non_ws_len = len("".join(text.split()))
            is_scanned = non_ws_len < scan_char_threshold
            ocr_used = False

            preview_png = b""
            pix = page.get_pixmap(dpi=150)
            if render_previews or (is_scanned and use_ocr):
                preview_png = pix.tobytes("png")

            if is_scanned and use_ocr and preview_png:
                img = Image.open(io.BytesIO(preview_png))
                ocr_text, ocr_words = _ocr_image(img, idx)
                if ocr_text.strip():
                    text = ocr_text.strip()
                    words = ocr_words
                    ocr_used = True

            pages.append(
                ParsedPage(
                    page_number=idx,
                    width=width,
                    height=height,
                    text=text,
                    words=words,
                    tables=plumber_tables_by_page.get(idx, []),
                    is_scanned=is_scanned,
                    ocr_used=ocr_used,
                    preview_png=preview_png if render_previews else b"",
                )
            )
    else:
        img = Image.open(io.BytesIO(data))
        w, h = img.size
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="PNG")
        preview_png = buf.getvalue()
        text, words = ("", [])
        ocr_used = False
        if use_ocr:
            text, words = _ocr_image(img, 1)
            ocr_used = bool(text.strip())
        pages.append(
            ParsedPage(
                page_number=1,
                width=float(w),
                height=float(h),
                text=text.strip(),
                words=words,
                is_scanned=True,
                ocr_used=ocr_used,
                preview_png=preview_png if render_previews else b"",
            )
        )

    full_text = "\n\n".join(
        f"[Page {p.page_number}]\n{p.text}" for p in pages if p.text.strip()
    ).strip()
    return ParsedDocument(
        pages=pages,
        full_text=full_text,
        page_count=len(pages),
        any_scanned=any(p.is_scanned for p in pages),
        ocr_used=any(p.ocr_used for p in pages),
    )


def _union_bbox(boxes: list[list[float]]) -> list[float]:
    if not boxes:
        return [0.0, 0.0, 1.0, 1.0]
    return [
        round(min(b[0] for b in boxes), 4),
        round(min(b[1] for b in boxes), 4),
        round(max(b[2] for b in boxes), 4),
        round(max(b[3] for b in boxes), 4),
    ]


def build_chunks(
    parsed: ParsedDocument,
    *,
    chunk_size_tokens: int = 300,
    overlap_tokens: int = 40,
) -> list[TextChunk]:
    """Split parsed pages into overlapping word chunks with page numbers and bounding boxes."""
    chunks: list[TextChunk] = []
    chunk_idx = 0
    step = max(1, chunk_size_tokens - overlap_tokens)

    for page in parsed.pages:
        if page.words:
            n = len(page.words)
            for start in range(0, n, step):
                window = page.words[start : start + chunk_size_tokens]
                if not window:
                    break
                text = " ".join(w.text for w in window).strip()
                if text:
                    bbox = _union_bbox([w.bbox for w in window])
                    chunks.append(
                        TextChunk(
                            chunk_index=chunk_idx,
                            page=page.page_number,
                            text=text,
                            bbox={"page": page.page_number, "rect": bbox},
                        )
                    )
                    chunk_idx += 1
                if start + chunk_size_tokens >= n:
                    break
        elif page.text.strip():
            tokens = page.text.split()
            n = len(tokens)
            for start in range(0, n, step):
                window_tokens = tokens[start : start + chunk_size_tokens]
                text = " ".join(window_tokens).strip()
                if text:
                    chunks.append(
                        TextChunk(
                            chunk_index=chunk_idx,
                            page=page.page_number,
                            text=text,
                            bbox={"page": page.page_number, "rect": [0.05, 0.05, 0.95, 0.95]},
                        )
                    )
                    chunk_idx += 1
                if start + chunk_size_tokens >= n:
                    break
    return chunks


def match_field_bboxes(
    parsed: ParsedDocument,
    fields: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Locate bounding boxes on pages for extracted scalar fields to highlight in the review UI."""
    targets: dict[str, str] = {}
    for key in ("vendor", "invoice_number", "date", "currency"):
        val = str(fields.get(key, "")).strip()
        if val:
            targets[key] = val
    for key in ("subtotal", "tax", "total"):
        raw = fields.get(key)
        if raw is not None:
            try:
                num = float(raw)
                targets[key] = f"{num:.2f}"
            except (TypeError, ValueError):
                pass

    matched: dict[str, dict[str, Any]] = {}
    for field_name, target in targets.items():
        clean_target = target.lower().strip()
        target_tokens = [t.strip(",:$") for t in clean_target.split() if t.strip(",:$")]
        if not target_tokens:
            continue

        found = False
        for page in parsed.pages:
            if not page.words:
                continue
            words_norm = [w.text.lower().strip(",:$") for w in page.words]
            # Exact phrase / multi-token window match
            k = len(target_tokens)
            for i in range(len(words_norm) - k + 1):
                if words_norm[i : i + k] == target_tokens:
                    rect = _union_bbox([w.bbox for w in page.words[i : i + k]])
                    matched[field_name] = {"page": page.page_number, "bbox": rect}
                    found = True
                    break
            if found:
                break
            # Fallback substring match on single token (e.g. "INV-1042" or "1250.00")
            for w, wn in zip(page.words, words_norm, strict=True):
                if clean_target in wn or (len(target_tokens[0]) >= 3 and target_tokens[0] == wn):
                    matched[field_name] = {"page": page.page_number, "bbox": w.bbox}
                    found = True
                    break
            if found:
                break
    return matched
