"""Generate deterministic synthetic invoices (100) and receipts (30) across 6 layouts + Q&A set.

Splits invoices into 80 development samples and 20 untouched held-out test samples.
Zero real personal data is used.
"""

from __future__ import annotations

import io
import json
import random
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from faker import Faker
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

DATA_DIR = Path(__file__).resolve().parent / "data"

CURRENCIES = ["USD", "USD", "USD", "EUR", "GBP", "INR"]
ITEMS_CATALOG = [
    ("Industrial Acrylic Paint", 45.00),
    ("Heavy Duty Primer 5L", 38.50),
    ("Cloud Compute Cluster", 240.00),
    ("Managed Postgres Node", 180.00),
    ("Security Audit Retainer", 450.00),
    ("Thermal Label Rolls (24pk)", 29.00),
    ("Ergonomic Desk Chair", 320.00),
    ("Stainless Fastener Kit", 18.75),
    ("Network Switch 24-Port", 215.00),
    ("Laser Toner Cartridge", 64.00),
]


@dataclass
class LineItemGT:
    description: str
    quantity: float
    unit_price: float
    amount: float


@dataclass
class SampleRecord:
    sample_id: str
    split: str  # "train_80" | "test_20" | "receipts_30"
    layout: str
    is_scanned: bool
    doc_type: str
    relative_path: str
    mime_type: str
    vendor: str
    invoice_number: str
    date: str
    currency: str
    subtotal: float
    tax: float
    total: float
    line_items: list[LineItemGT]


def _render_digital_pdf(rec: SampleRecord, out_path: Path) -> None:
    c = canvas.Canvas(str(out_path), pagesize=letter)
    layout = rec.layout

    if layout == "corporate_grid":
        c.setFont("Helvetica-Bold", 16)
        c.drawString(60, 740, f"Vendor: {rec.vendor}")
        c.setFont("Helvetica", 10)
        c.drawString(60, 715, f"Invoice Number: {rec.invoice_number}")
        c.drawString(360, 715, f"Invoice Date: {rec.date}")
        c.drawString(60, 698, f"Currency: {rec.currency}")
        c.line(60, 680, 540, 680)
        y = 655
        for item in rec.line_items:
            c.drawString(
                60,
                y,
                f"{item.description} {int(item.quantity)} {item.unit_price:.2f} {item.amount:.2f}",
            )
            y -= 20
        c.line(60, y - 5, 540, y - 5)
        c.drawString(380, y - 28, f"Subtotal: {rec.subtotal:.2f}")
        c.drawString(380, y - 46, f"Tax: {rec.tax:.2f}")
        c.setFont("Helvetica-Bold", 11)
        c.drawString(380, y - 66, f"Total: {rec.total:.2f}")

    elif layout == "compact_hardware":
        c.setFont("Courier-Bold", 14)
        c.drawString(72, 730, f"Supplier: {rec.vendor}")
        c.setFont("Courier", 10)
        c.drawString(72, 710, f"Inv # {rec.invoice_number} | Date: {rec.date} | {rec.currency}")
        y = 670
        for item in rec.line_items:
            c.drawString(
                72,
                y,
                f"{item.description} {int(item.quantity)} {item.unit_price:.2f} {item.amount:.2f}",
            )
            y -= 18
        c.drawString(72, y - 20, f"Sub-total: {rec.subtotal:.2f}")
        c.drawString(72, y - 36, f"GST/Tax: {rec.tax:.2f}")
        c.drawString(72, y - 54, f"Grand Total: {rec.total:.2f}")

    elif layout == "consulting_statement":
        c.setFont("Times-Bold", 15)
        c.drawString(65, 735, "COMMERCIAL INVOICE")
        c.setFont("Times-Roman", 11)
        c.drawString(65, 710, f"From: {rec.vendor}")
        c.drawString(65, 692, f"Invoice No: {rec.invoice_number}")
        c.drawString(65, 674, f"Issue Date: {rec.date}")
        c.drawString(65, 656, f"Currency: {rec.currency}")
        y = 615
        for item in rec.line_items:
            c.drawString(
                65,
                y,
                f"{item.description} {int(item.quantity)} {item.unit_price:.2f} {item.amount:.2f}",
            )
            y -= 22
        c.drawString(65, y - 20, f"Subtotal: {rec.subtotal:.2f}")
        c.drawString(65, y - 38, f"Tax: {rec.tax:.2f}")
        c.drawString(65, y - 56, f"Amount Due Total: {rec.total:.2f}")

    elif layout == "international_tax":
        c.setFont("Helvetica-Bold", 14)
        c.drawString(72, 740, f"Company: {rec.vendor}")
        c.setFont("Helvetica", 10)
        c.drawString(72, 720, f"Invoice Number: {rec.invoice_number}")
        c.drawString(72, 704, f"Date: {rec.date}")
        c.drawString(72, 688, f"Currency: {rec.currency}")
        y = 640
        for item in rec.line_items:
            c.drawString(
                72,
                y,
                f"{item.description} {int(item.quantity)} {item.unit_price:.2f} {item.amount:.2f}",
            )
            y -= 20
        c.drawString(72, y - 20, f"Subtotal: {rec.subtotal:.2f}")
        c.drawString(72, y - 38, f"VAT: {rec.tax:.2f}")
        c.drawString(72, y - 56, f"Total: {rec.total:.2f}")

    else:
        # POS receipt PDF
        c.setFont("Courier-Bold", 13)
        c.drawString(90, 740, f"Merchant: {rec.vendor}")
        c.setFont("Courier", 10)
        c.drawString(90, 720, "POS RECEIPT - Thank you for shopping")
        c.drawString(90, 702, f"Receipt #: {rec.invoice_number}")
        c.drawString(90, 686, f"Date: {rec.date}   Currency: {rec.currency}")
        y = 650
        for item in rec.line_items:
            c.drawString(
                90,
                y,
                f"{item.description} {int(item.quantity)} {item.unit_price:.2f} {item.amount:.2f}",
            )
            y -= 18
        c.drawString(90, y - 16, f"Subtotal: {rec.subtotal:.2f}")
        c.drawString(90, y - 34, f"Tax: {rec.tax:.2f}")
        c.drawString(90, y - 52, f"Total: {rec.total:.2f}")

    c.save()


def _render_scanned_pdf(rec: SampleRecord, out_path: Path, rng: random.Random) -> None:
    """Render invoice onto a bitmap image with subtle rotation and blur, then embed into PDF."""
    img = Image.new("RGB", (850, 1100), color="white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=20)

    lines = [
        f"Vendor: {rec.vendor}",
        f"Invoice Number: {rec.invoice_number}",
        f"Invoice Date: {rec.date}",
        f"Currency: {rec.currency}",
        "",
    ]
    for item in rec.line_items:
        lines.append(
            f"{item.description} {int(item.quantity)} {item.unit_price:.2f} {item.amount:.2f}"
        )
    lines.extend(
        [
            "",
            f"Subtotal: {rec.subtotal:.2f}",
            f"Tax: {rec.tax:.2f}",
            f"Total: {rec.total:.2f}",
        ]
    )

    y = 70
    for ln in lines:
        draw.text((70, y), ln, fill=(18, 18, 22), font=font)
        y += 38

    angle = rng.uniform(-1.8, 1.8)
    rotated = img.rotate(angle, fillcolor="white", resample=Image.Resampling.BILINEAR)
    blurred = rotated.filter(ImageFilter.GaussianBlur(radius=0.4))

    buf = io.BytesIO()
    blurred.save(buf, format="PNG")
    buf.seek(0)

    c = canvas.Canvas(str(out_path), pagesize=letter)
    c.drawImage(ImageReader(buf), 0, 0, width=612, height=792)
    c.save()


def generate_all(seed: int = 42) -> tuple[list[SampleRecord], list[dict[str, Any]]]:
    rng = random.Random(seed)
    fake = Faker()
    Faker.seed(seed)

    for sub in ("train_80", "test_20", "receipts_30"):
        (DATA_DIR / sub).mkdir(parents=True, exist_ok=True)

    records: list[SampleRecord] = []
    digital_layouts = [
        "corporate_grid",
        "compact_hardware",
        "consulting_statement",
        "international_tax",
    ]
    start_dt = date(2026, 1, 5)

    # Create a pool of recurring vendors in train_80 so SQL vs RAG multi-invoice sums are tested
    recurring_vendors = [fake.company().replace(",", "") for _ in range(10)]

    # 100 synthetic invoices: 80 train + 20 untouched test_20
    for idx in range(100):
        split = "train_80" if idx < 80 else "test_20"
        is_scanned = idx % 5 == 4  # 20% scanned/noisy rotated PDFs
        layout = "scanned_noisy" if is_scanned else digital_layouts[idx % len(digital_layouts)]

        if split == "train_80" and idx < 30:
            vendor = recurring_vendors[idx % len(recurring_vendors)]
        else:
            vendor = fake.company().replace(",", "")
        inv_num = f"INV-{2000 + idx}"
        inv_date = (start_dt + timedelta(days=rng.randint(0, 120))).strftime("%Y-%m-%d")
        currency = CURRENCIES[idx % len(CURRENCIES)]

        n_items = rng.randint(1, 3)
        chosen = rng.sample(ITEMS_CATALOG, k=n_items)
        line_items: list[LineItemGT] = []
        for desc, unit_p in chosen:
            qty = float(rng.randint(1, 4))
            amt = round(qty * unit_p, 2)
            line_items.append(
                LineItemGT(description=desc, quantity=qty, unit_price=unit_p, amount=amt)
            )

        subtotal = round(sum(i.amount for i in line_items), 2)
        tax = round(subtotal * 0.10, 2)
        total = round(subtotal + tax, 2)

        filename = f"{inv_num.lower()}.pdf"
        rel_path = f"{split}/{filename}"
        rec = SampleRecord(
            sample_id=f"inv_{idx:03d}",
            split=split,
            layout=layout,
            is_scanned=is_scanned,
            doc_type="invoice",
            relative_path=rel_path,
            mime_type="application/pdf",
            vendor=vendor,
            invoice_number=inv_num,
            date=inv_date,
            currency=currency,
            subtotal=subtotal,
            tax=tax,
            total=total,
            line_items=line_items,
        )
        out_path = DATA_DIR / rel_path
        if is_scanned:
            _render_scanned_pdf(rec, out_path, rng)
        else:
            _render_digital_pdf(rec, out_path)
        records.append(rec)

    # 30 synthetic POS receipts
    for r_idx in range(30):
        vendor = f"{fake.last_name()} Supply Mart"
        rcp_num = f"RCP-{5000 + r_idx}"
        rcp_date = (start_dt + timedelta(days=rng.randint(0, 120))).strftime("%Y-%m-%d")
        desc, unit_p = ITEMS_CATALOG[r_idx % len(ITEMS_CATALOG)]
        qty = float(rng.randint(1, 2))
        amt = round(qty * unit_p, 2)
        subtotal = amt
        tax = round(subtotal * 0.08, 2)
        total = round(subtotal + tax, 2)
        rel_path = f"receipts_30/{rcp_num.lower()}.pdf"
        rec = SampleRecord(
            sample_id=f"rcp_{r_idx:03d}",
            split="receipts_30",
            layout="pos_receipt",
            is_scanned=False,
            doc_type="receipt",
            relative_path=rel_path,
            mime_type="application/pdf",
            vendor=vendor,
            invoice_number=rcp_num,
            date=rcp_date,
            currency="USD",
            subtotal=subtotal,
            tax=tax,
            total=total,
            line_items=[LineItemGT(description=desc, quantity=qty, unit_price=unit_p, amount=amt)],
        )
        _render_digital_pdf(rec, DATA_DIR / rel_path)
        records.append(rec)

    # Generate 35 Q&A evaluation pairs across invoices
    qa_pairs: list[dict[str, Any]] = []
    train_invoices = [r for r in records if r.split == "train_80"]
    seeded_35 = train_invoices[:35]

    # Group totals per vendor across the 35 seeded invoices so multi-doc SQL sums are tested
    # Kept per currency: amounts in different currencies are never added together.
    vendor_totals: dict[str, dict[str, float]] = {}
    vendor_first_doc: dict[str, str] = {}
    for rec in seeded_35:
        by_currency = vendor_totals.setdefault(rec.vendor, {})
        by_currency[rec.currency] = round(by_currency.get(rec.currency, 0.0) + rec.total, 2)
        vendor_first_doc.setdefault(rec.vendor, rec.relative_path)

    multi_doc_vendors = [
        v for v in vendor_totals if sum(1 for r in seeded_35 if r.vendor == v) >= 2
    ]
    sql_vendors = multi_doc_vendors + [v for v in vendor_totals if v not in multi_doc_vendors]

    for i, vendor_name in enumerate(sql_vendors[:18]):
        qa_pairs.append(
            {
                "id": f"qa_sql_{i:02d}",
                "question": f"How much did we pay {vendor_name} in total?",
                "expected_route": "sql",
                "expected_fact": [
                    f"total {cur} {amount:.2f}"
                    for cur, amount in sorted(vendor_totals[vendor_name].items())
                ],
                "expected_document": vendor_first_doc[vendor_name],
                "expected_page": 1,
            }
        )
    for i, rec in enumerate(train_invoices[18:35]):
        item_desc = rec.line_items[0].description
        qa_pairs.append(
            {
                "id": f"qa_rag_{i:02d}",
                "question": f"Which document includes {rec.invoice_number} for {item_desc}?",
                "expected_route": "vector_search",
                "expected_fact": rec.invoice_number,
                "expected_document": rec.relative_path,
                "expected_page": 1,
            }
        )

    manifest_path = DATA_DIR / "manifest.json"
    manifest_path.write_text(
        json.dumps([asdict(r) for r in records], indent=2),
        encoding="utf-8",
    )
    qa_path = DATA_DIR / "qa_dataset.json"
    qa_path.write_text(json.dumps(qa_pairs, indent=2), encoding="utf-8")
    return records, qa_pairs


if __name__ == "__main__":
    recs, qas = generate_all()
    print(f"Generated {len(recs)} documents and {len(qas)} Q&A test pairs in {DATA_DIR}")
