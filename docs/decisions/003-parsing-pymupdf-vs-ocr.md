# ADR 003 (E3): PDF Parsing & OCR Fallback (PyMuPDF + pdfplumber + Tesseract)

- **Status:** Accepted
- **Date:** 2026-12-11

## Benchmark (`bench/run_all.py`, Docker worker with Tesseract 5.5)
| Document Type | Method | p50 Latency | Avg Extracted Chars |
|---|---|---:|---:|
| Digital PDFs | PyMuPDF + `pdfplumber` tables | 7.9 ms | 210.4 chars |
| Scanned / Rotated Bitmap PDFs | Auto-detected -> Tesseract OCR | 297.82 ms | 211.0 chars |

## Decision
Use **PyMuPDF + `pdfplumber`** as the fast primary parser and automatically fall back to **Tesseract OCR** (`pytesseract.image_to_data`) only when a page has fewer than 25 non-whitespace text characters (`is_scanned=True`).

## Rationale
Digital PDFs parse ~37x faster with exact vector text coordinates and zero OCR noise, while Tesseract OCR handles rotated/blurred scans at zero API cost inside the worker container and preserves word-level normalized bounding boxes `[x0, y0, x1, y1]`.
