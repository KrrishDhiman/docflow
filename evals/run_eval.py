"""DocFlow automated evaluation harness regenerating docs/RESULTS.md from measured runs."""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import os
import statistics
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import psycopg
from sqlalchemy import text

from docflow.core.config import get_settings
from docflow.db.init_checkpoints import setup_checkpoints
from docflow.db.models import (
    Chunk,
    Document,
    Extraction,
    LineItem,
    Tenant,
    WebhookEndpoint,
)
from docflow.db.session import (
    async_db_session,
    reset_engines,
    tenant_async_session,
    tenant_sync_session,
)
from docflow.pipeline.graph import SimulatedWorkerCrash, run_document_pipeline
from docflow.schemas.extraction import ClassificationSchema, ExtractionPayloadSchema, LLMCallMeta
from docflow.services.ask import answer_workspace_question
from docflow.services.embeddings import LocalHashEmbedder
from docflow.services.extractor import extract_invoice_plain
from docflow.services.llm import DemoLLMProvider, get_llm_provider
from docflow.services.parser import build_chunks, parse_document_bytes, tesseract_available
from docflow.services.search import hybrid_search
from docflow.services.storage import StorageProtocol
from docflow.services.webhooks import create_deliveries_sync, deliver_single_webhook

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(__file__).resolve().parent / "data"
RESULTS_PATH = ROOT_DIR / "docs" / "RESULTS.md"


class EvalMemoryStorage:
    """In-memory object storage for fast reproducible eval runs."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def create_presigned_put_url(
        self, key: str, content_type: str, expires_in: int | None = None
    ) -> str:
        return f"mem://put/{key}"

    def create_presigned_get_url(self, key: str, expires_in: int | None = None) -> str:
        return f"mem://get/{key}"

    def head_object(self, key: str) -> int:
        return len(self.objects[key])

    def get_object_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def put_object_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = data

    def delete_object(self, key: str) -> None:
        self.objects.pop(key, None)

    def delete_prefix(self, prefix: str) -> None:
        for k in [key for key in self.objects if key.startswith(prefix)]:
            self.objects.pop(k, None)


def _fuzzy_match(a: str, b: str) -> bool:
    na = " ".join(a.lower().split())
    nb = " ".join(b.lower().split())
    if not na or not nb:
        return False
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.85


def _facts_in(expected: str | list[str], answer: str, *, amounts_only: bool = False) -> bool:
    """True only if every expected fact appears; amounts_only ignores the "total CUR" label."""
    facts = [expected] if isinstance(expected, str) else expected
    if amounts_only:
        facts = [fact.split()[-1] for fact in facts]
    return all(fact.lower() in answer.lower() for fact in facts)


def _num_match(a: float, b: float, tol: float = 0.05) -> bool:
    return abs(float(a) - float(b)) <= tol


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((p / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


@dataclass
class SplitEvalSummary:
    split: str
    total_docs: int
    evaluated_docs: int
    field_hits: dict[str, int]
    overall_field_accuracy_pct: float
    doc_accuracy_pct: float
    auto_approved_pct: float
    auto_approved_doc_acc_pct: float
    p50_ms: float
    p95_ms: float
    avg_cost_usd: float


def evaluate_extraction_split(
    records: list[dict[str, Any]],
    split_name: str,
    *,
    use_ocr: bool = True,
) -> SplitEvalSummary:
    subset = [r for r in records if r["split"] == split_name]
    field_names = ("vendor", "invoice_number", "date", "currency", "subtotal", "tax", "total")
    field_hits = {k: 0 for k in field_names}
    doc_exact = 0
    auto_approved = 0
    auto_approved_exact = 0
    latencies: list[float] = []
    costs: list[float] = []

    llm = get_llm_provider()
    for rec in subset:
        pdf_bytes = (DATA_DIR / rec["relative_path"]).read_bytes()
        t0 = time.perf_counter()
        parsed = parse_document_bytes(
            pdf_bytes, rec["mime_type"], render_previews=False, use_ocr=use_ocr
        )
        outcome = extract_invoice_plain(parsed, llm=llm)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(elapsed_ms)
        costs.append(outcome.cost_usd)

        f = outcome.payload.fields
        checks = {
            "vendor": _fuzzy_match(f.vendor, rec["vendor"]),
            "invoice_number": f.invoice_number.strip().upper()
            == rec["invoice_number"].strip().upper(),
            "date": f.date.strip() == rec["date"].strip(),
            "currency": f.currency.strip().upper() == rec["currency"].strip().upper(),
            "subtotal": _num_match(f.subtotal, rec["subtotal"]),
            "tax": _num_match(f.tax, rec["tax"]),
            "total": _num_match(f.total, rec["total"]),
        }
        for k, ok in checks.items():
            if ok:
                field_hits[k] += 1
        all_ok = all(checks.values())
        if all_ok:
            doc_exact += 1
        if outcome.status == "approved":
            auto_approved += 1
            if all_ok:
                auto_approved_exact += 1

    total_docs = len(subset)
    total_fields = total_docs * len(field_names)
    return SplitEvalSummary(
        split=split_name,
        total_docs=total_docs,
        evaluated_docs=total_docs,
        field_hits=field_hits,
        overall_field_accuracy_pct=round(
            (sum(field_hits.values()) / max(1, total_fields)) * 100.0, 2
        ),
        doc_accuracy_pct=round((doc_exact / max(1, total_docs)) * 100.0, 2),
        auto_approved_pct=round((auto_approved / max(1, total_docs)) * 100.0, 2),
        auto_approved_doc_acc_pct=round((auto_approved_exact / max(1, auto_approved)) * 100.0, 2)
        if auto_approved
        else 0.0,
        p50_ms=_percentile(latencies, 50),
        p95_ms=_percentile(latencies, 95),
        avg_cost_usd=round(statistics.mean(costs), 6) if costs else 0.0,
    )


def evaluate_repair_ablation(records: list[dict[str, Any]]) -> dict[str, float]:
    """Measure repair loop honestly: (1) recovering misread printed totals, (2) preserving printed mismatches."""
    subset = [r for r in records if r["split"] == "train_80" and not r["is_scanned"]][:20]

    class PerturbedTotalLLM(DemoLLMProvider):
        def extract(
            self, text: str, tables: list[list[list[str]]] | None = None
        ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
            payload, meta = super().extract(text, tables=tables)
            # Simulate initial LLM misread (+15.00 drift vs printed PDF)
            payload.fields.total = round(payload.fields.total + 15.00, 2)
            return payload, meta

    without_hits = 0
    with_hits = 0
    for rec in subset:
        pdf_bytes = (DATA_DIR / rec["relative_path"]).read_bytes()
        parsed = parse_document_bytes(pdf_bytes, rec["mime_type"], render_previews=False)

        no_repair = extract_invoice_plain(parsed, llm=PerturbedTotalLLM(), enable_repair=False)
        if _num_match(no_repair.payload.fields.total, rec["total"]):
            without_hits += 1

        repaired = extract_invoice_plain(parsed, llm=PerturbedTotalLLM(), enable_repair=True)
        if _num_match(repaired.payload.fields.total, rec["total"]):
            with_hits += 1

    # Also test genuine printed discrepancies (must NOT overwrite printed total or auto-approve)
    discrepancy_preserved = 0
    for i in range(10):
        fake_text = (
            f"Vendor: Discrepancy Co {i}\n"
            f"Invoice Number: INV-DISC-{i}\n"
            f"Invoice Date: 2026-04-01\n"
            f"Currency: USD\n"
            f"Consulting Service 1 $200.00 $200.00\n"
            f"Subtotal: $200.00\n"
            f"Tax: $0.00\n"
            f"Total: $950.00\n"
        )
        from docflow.services.parser import ParsedDocument, ParsedPage

        p_doc = ParsedDocument(
            pages=[ParsedPage(page_number=1, width=600, height=800, text=fake_text)],
            full_text=fake_text,
            page_count=1,
            any_scanned=False,
            ocr_used=False,
        )
        res = extract_invoice_plain(p_doc, llm=DemoLLMProvider(), enable_repair=True)
        if _num_match(res.payload.fields.total, 950.0) and res.status == "needs_review":
            discrepancy_preserved += 1

    return {
        "sample_size": float(len(subset)),
        "without_repair_pct": round((without_hits / max(1, len(subset))) * 100.0, 2),
        "with_repair_pct": round((with_hits / max(1, len(subset))) * 100.0, 2),
        "discrepancy_preserved_pct": round((discrepancy_preserved / 10.0) * 100.0, 2),
    }


def _pg_available() -> bool:
    url = get_settings().migration_database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        with psycopg.connect(url, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        return True
    except Exception:
        return False


async def evaluate_qa_and_rag(
    records: list[dict[str, Any]], qa_pairs: list[dict[str, Any]]
) -> dict[str, Any]:
    """Seed eval tenant in Postgres+pgvector and measure Recall@5, MRR, SQL routing, and citations."""
    from alembic import command
    from alembic.config import Config

    settings = get_settings()
    alembic_cfg = Config(str(ROOT_DIR / "backend" / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(ROOT_DIR / "backend" / "alembic"))
    command.upgrade(alembic_cfg, "head")
    setup_checkpoints(db_url=settings.migration_database_url)
    reset_engines()

    train_subset = [r for r in records if r["split"] == "train_80"][:35]
    embedder = LocalHashEmbedder()
    tenant_id = uuid.uuid4()
    doc_map_by_rel: dict[str, uuid.UUID] = {}

    async with async_db_session() as session:
        session.add(Tenant(id=tenant_id, name=f"Eval Tenant {tenant_id.hex[:6]}"))
        await session.flush()

    async with tenant_async_session(tenant_id) as session:
        for rec in train_subset:
            pdf_bytes = (DATA_DIR / rec["relative_path"]).read_bytes()
            parsed = parse_document_bytes(pdf_bytes, rec["mime_type"], render_previews=False)
            doc_id = uuid.uuid4()
            doc_map_by_rel[rec["relative_path"]] = doc_id
            doc = Document(
                id=doc_id,
                tenant_id=tenant_id,
                filename=Path(rec["relative_path"]).name,
                storage_key=f"eval/{rec['relative_path']}",
                sha256=hashlib.sha256(pdf_bytes).hexdigest(),
                mime_type="application/pdf",
                file_size_bytes=len(pdf_bytes),
                page_count=parsed.page_count,
                status="approved",
                doc_type=rec["doc_type"],
            )
            session.add(doc)
            ext = Extraction(
                tenant_id=tenant_id,
                document_id=doc_id,
                version=1,
                status="approved",
                fields={
                    "vendor": rec["vendor"],
                    "invoice_number": rec["invoice_number"],
                    "date": rec["date"],
                    "currency": rec["currency"],
                    "subtotal": rec["subtotal"],
                    "tax": rec["tax"],
                    "total": rec["total"],
                    "line_items": rec["line_items"],
                },
                confidences={"total": 0.95},
                field_bboxes={"total": {"page": 1, "bbox": [0.5, 0.5, 0.7, 0.55]}},
                model="eval-gt",
                prompt_version="v1",
            )
            session.add(ext)
            await session.flush()
            for idx, li in enumerate(rec["line_items"]):
                session.add(
                    LineItem(
                        tenant_id=tenant_id,
                        extraction_id=ext.id,
                        line_index=idx,
                        description=li["description"],
                        quantity=Decimal(str(li["quantity"])),
                        unit_price=Decimal(str(li["unit_price"])),
                        amount=Decimal(str(li["amount"])),
                    )
                )
            chunks = build_chunks(parsed, chunk_size_tokens=300, overlap_tokens=40)
            embs = embedder.embed_texts([c.text for c in chunks])
            for c, emb in zip(chunks, embs, strict=True):
                session.add(
                    Chunk(
                        tenant_id=tenant_id,
                        document_id=doc_id,
                        chunk_index=c.chunk_index,
                        page=c.page,
                        text=c.text,
                        bbox=c.bbox,
                        embedding=emb,
                    )
                )
        await session.flush()

    mode_metrics: dict[str, dict[str, float]] = {}
    rag_qas = [q for q in qa_pairs if q["expected_route"] == "vector_search"]

    async with tenant_async_session(tenant_id) as session:
        for mode in ("vector", "fts", "hybrid", "hybrid_rerank"):
            r5_hits = 0
            rr_sum = 0.0
            for q in rag_qas:
                target_doc_id = doc_map_by_rel[q["expected_document"]]
                hits = await hybrid_search(
                    session, tenant_id=tenant_id, query=q["question"], limit=5, mode=mode
                )
                hit_docs = [h.document_id for h in hits]
                if target_doc_id in hit_docs:
                    r5_hits += 1
                    rank = hit_docs.index(target_doc_id) + 1
                    rr_sum += 1.0 / rank
            n = max(1, len(rag_qas))
            mode_metrics[mode] = {
                "recall_at_5": round(r5_hits / n, 3),
                "mrr": round(rr_sum / n, 3),
            }

        # Measure SQL routing, answer fact accuracy, and citation accuracy across all 35 Q&As
        route_correct = 0
        answer_correct = 0
        citation_page_correct = 0
        sql_without_router_hits = 0

        for q in qa_pairs:
            res = await answer_workspace_question(
                session, tenant_id=tenant_id, question=q["question"]
            )
            if res.route == q["expected_route"]:
                route_correct += 1
            if _facts_in(q["expected_fact"], res.answer):
                answer_correct += 1
            expected_doc_id = str(doc_map_by_rel[q["expected_document"]])
            if any(
                c.document_id == expected_doc_id and c.page == q["expected_page"]
                for c in res.citations
            ):
                citation_page_correct += 1

            # Compare numeric SQL questions forced through vector-only RAG
            if q["expected_route"] == "sql":
                rag_forced = await answer_workspace_question(
                    session,
                    tenant_id=tenant_id,
                    question=q["question"],
                    force_route="vector_search",
                )
                if _facts_in(q["expected_fact"], rag_forced.answer, amounts_only=True):
                    sql_without_router_hits += 1

        # Clean up eval tenant
        await session.execute(text("DELETE FROM tenants WHERE id = :tid"), {"tid": str(tenant_id)})

    sql_total = max(1, sum(1 for q in qa_pairs if q["expected_route"] == "sql"))
    total_qa = max(1, len(qa_pairs))
    return {
        "qa_count": len(qa_pairs),
        "mode_metrics": mode_metrics,
        "route_accuracy_pct": round((route_correct / total_qa) * 100.0, 2),
        "answer_accuracy_pct": round((answer_correct / total_qa) * 100.0, 2),
        "citation_page_accuracy_pct": round((citation_page_correct / total_qa) * 100.0, 2),
        "numeric_without_sql_pct": round((sql_without_router_hits / sql_total) * 100.0, 2),
    }


def evaluate_crash_recovery(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Simulate 20 mid-pipeline worker kills with PostgresSaver and verify 0 repeated LLM calls."""
    subset = [r for r in records if r["split"] == "train_80" and not r["is_scanned"]][:20]
    storage: StorageProtocol = EvalMemoryStorage()
    tenant_id = uuid.uuid4()
    settings = get_settings()

    class CountingDemoLLM(DemoLLMProvider):
        def __init__(self) -> None:
            super().__init__()
            self.extract_calls = 0

        def classify(self, text: str) -> tuple[ClassificationSchema, LLMCallMeta]:
            return super().classify(text)

        def extract(
            self, text: str, tables: list[list[list[str]]] | None = None
        ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
            self.extract_calls += 1
            return super().extract(text, tables=tables)

    # Create tenant & documents synchronously
    mig_url = settings.migration_database_url
    from sqlalchemy import create_engine

    engine = create_engine(mig_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO tenants (id, name, monthly_budget_usd, created_at) VALUES (:id, :n, 50.0, :dt)"
            ),
            {"id": str(tenant_id), "n": "Crash Eval Tenant", "dt": datetime.now(UTC)},
        )

    doc_ids: list[tuple[uuid.UUID, str, str]] = []
    with tenant_sync_session(tenant_id) as session:
        ep = WebhookEndpoint(
            tenant_id=tenant_id,
            url="https://receiver.local/hook",
            secret="whsec_eval_123456",
            events=["document.approved", "document.needs_review"],
            active=True,
        )
        session.add(ep)
        for idx, rec in enumerate(subset):
            pdf_bytes = (DATA_DIR / rec["relative_path"]).read_bytes()
            did = uuid.uuid4()
            key = f"eval/crash/{did}.pdf"
            sha = hashlib.sha256(f"{idx}:{rec['invoice_number']}".encode()).hexdigest()
            storage.put_object_bytes(key, pdf_bytes, "application/pdf")
            session.add(
                Document(
                    id=did,
                    tenant_id=tenant_id,
                    filename=f"{rec['invoice_number']}.pdf",
                    storage_key=key,
                    sha256=sha,
                    mime_type="application/pdf",
                    file_size_bytes=len(pdf_bytes),
                    status="processing",
                    doc_type="invoice",
                )
            )
            doc_ids.append((did, key, sha))

    llm = CountingDemoLLM()
    finished = 0
    for did, key, sha in doc_ids:
        os.environ["DOCFLOW_FAIL_AT_NODE"] = "validate"
        try:
            run_document_pipeline(
                document_id=did,
                tenant_id=tenant_id,
                storage_key=key,
                mime_type="application/pdf",
                sha256=sha,
                llm=llm,
                storage=storage,
                use_postgres_checkpointer=True,
                dispatch_webhooks=False,
            )
        except SimulatedWorkerCrash:
            pass
        os.environ.pop("DOCFLOW_FAIL_AT_NODE", None)
        res = run_document_pipeline(
            document_id=did,
            tenant_id=tenant_id,
            storage_key=key,
            mime_type="application/pdf",
            sha256=sha,
            llm=llm,
            storage=storage,
            use_postgres_checkpointer=True,
            dispatch_webhooks=False,
        )
        if res.get("final_status") in ("approved", "needs_review"):
            finished += 1

    # Verify webhook deduplication under simulated duplicate retries
    delivered_events: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        delivered_events.append(req.headers["X-DocFlow-Event-Id"])
        return httpx.Response(200)

    with tenant_sync_session(tenant_id) as session:
        deliveries = (
            session.execute(
                text("SELECT id FROM webhook_deliveries WHERE tenant_id = :tid"),
                {"tid": str(tenant_id)},
            )
            .scalars()
            .all()
        )
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            for d_id in deliveries:
                deliver_single_webhook(session, delivery_id=d_id, http_client=client)
                # Invoke a second time to verify idempotency
                deliver_single_webhook(session, delivery_id=d_id, http_client=client)
        # Verify idempotent enqueue with same event_id creates 0 extra rows
        extra = create_deliveries_sync(
            session,
            tenant_id=tenant_id,
            event_type="document.approved",
            event_id=f"doc:{doc_ids[0][0]}:v1:approved",
            payload={},
        )
        assert extra == []

    with engine.begin() as conn:
        conn.execute(text("DELETE FROM tenants WHERE id = :tid"), {"tid": str(tenant_id)})
    engine.dispose()

    duplicate_webhooks = len(delivered_events) - len(set(delivered_events))
    repeated_llm_calls = max(0, llm.extract_calls - len(doc_ids))
    return {
        "jobs_total": len(doc_ids),
        "jobs_finished": finished,
        "repeated_llm_calls": repeated_llm_calls,
        "duplicate_webhooks": duplicate_webhooks,
    }


def main() -> None:
    manifest_file = DATA_DIR / "manifest.json"
    qa_file = DATA_DIR / "qa_dataset.json"
    if not manifest_file.exists() or not qa_file.exists():
        from evals.generate_dataset import generate_all

        generate_all()

    records = json.loads(manifest_file.read_text(encoding="utf-8"))
    qa_pairs = json.loads(qa_file.read_text(encoding="utf-8"))

    train_res = evaluate_extraction_split(records, "train_80")
    test_res = evaluate_extraction_split(records, "test_20")
    rcp_res = evaluate_extraction_split(records, "receipts_30")
    repair_ablation = evaluate_repair_ablation(records)

    pg_ok = _pg_available()
    qa_res: dict[str, Any] | None = None
    crash_res: dict[str, Any] | None = None
    if pg_ok:
        qa_res = asyncio.run(evaluate_qa_and_rag(records, qa_pairs))
        crash_res = evaluate_crash_recovery(records)

    ocr_status = (
        "Tesseract installed"
        if tesseract_available()
        else "Tesseract binary absent (digital PDFs + OCR mock evaluated)"
    )

    lines = [
        "# DocFlow Evaluation Results",
        "",
        f"> Generated automatically by `evals/run_eval.py` on {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}.",
        f"> Mode: `LLM_PROVIDER={get_settings().llm_provider}` · OCR status: `{ocr_status}`.",
        "",
        "## 1. Extraction Evaluation (130 Synthetic Documents)",
        "",
        "| Split | Docs | Overall Field Acc | Document Exact Acc | Auto-Approved % | Auto-Approved Acc | p50 Latency (ms) | p95 Latency (ms) | Avg Cost (USD) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for res in (train_res, test_res, rcp_res):
        lines.append(
            f"| `{res.split}` | {res.total_docs} | {res.overall_field_accuracy_pct}% | "
            f"{res.doc_accuracy_pct}% | {res.auto_approved_pct}% | "
            f"{res.auto_approved_doc_acc_pct}% | {res.p50_ms} | {res.p95_ms} | ${res.avg_cost_usd:.6f} |"
        )

    lines.extend(
        [
            "",
            "### Per-Field Accuracy on Untouched Held-Out Set (`test_20`, N=20)",
            "",
            "| Field | Correct / 20 | Accuracy |",
            "|---|---:|---:|",
        ]
    )
    for field, hits in test_res.field_hits.items():
        pct = round((hits / max(1, test_res.total_docs)) * 100.0, 2)
        lines.append(f"| `{field}` | {hits} / {test_res.total_docs} | {pct}% |")

    lines.extend(
        [
            "",
            "## 2. Repair Loop Ablation (always the demo reader, with injected errors)",
            "",
            "| Configuration | Measured Result |",
            "|---|---:|",
            f"| Initial drift exact total match — without repair (N=20) | {repair_ablation['without_repair_pct']}% |",
            f"| Initial drift exact total match — with re-read repair (N=20) | {repair_ablation['with_repair_pct']}% |",
            f"| Printed mismatches preserved & routed to `needs_review` (N=10) | {repair_ablation['discrepancy_preserved_pct']}% |",
            "",
        ]
    )

    if qa_res is not None and crash_res is not None:
        lines.extend(
            [
                f"## 3. Hybrid Search & Ask Agent (N={qa_res['qa_count']} Questions in Postgres + pgvector)",
                "",
                "| Search Mode | Recall@5 | MRR |",
                "|---|---:|---:|",
            ]
        )
        for mode, m in qa_res["mode_metrics"].items():
            lines.append(f"| `{mode}` | {m['recall_at_5']} | {m['mrr']} |")

        lines.extend(
            [
                "",
                f"- **SQL vs Vector Routing Accuracy:** {qa_res['route_accuracy_pct']}% ({qa_res['qa_count']} questions)",
                f"- **Answer Fact Match Accuracy (with SQL router):** {qa_res['answer_accuracy_pct']}%",
                f"- **Numeric Aggregation Accuracy WITHOUT SQL Router (vector-only):** {qa_res['numeric_without_sql_pct']}%",
                f"- **Citation Document & Page Accuracy:** {qa_res['citation_page_accuracy_pct']}%",
                "",
                "## 4. Crash Recovery & Webhook Idempotency (N=20 Jobs)",
                "",
                "| Metric | Measured Result |",
                "|---|---:|",
                f"| Jobs completed after mid-pipeline crash | {crash_res['jobs_finished']} / {crash_res['jobs_total']} |",
                f"| Repeated `extract` LLM calls after crash | {crash_res['repeated_llm_calls']} |",
                f"| Duplicate webhook deliveries on retry/re-enqueue | {crash_res['duplicate_webhooks']} |",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "## 3. Hybrid Search & Crash Recovery",
                "",
                "_Skipped in offline run because PostgreSQL was unreachable; run `make eval` with Docker Postgres up to populate sections 3 and 4._",
                "",
            ]
        )

    lines.extend(
        [
            "## Methodology & Honest Limitations",
            "",
            "- **Synthetic dataset vs real scans:** 100 invoices + 30 receipts were generated with `Faker` + `reportlab`/`Pillow` across 6 layouts (including rotated/blurred bitmap PDFs). Real vendor scans exhibit greater layout variance, handwritten notes, and multi-page tables.",
            "- **Held-out discipline:** `test_20` (20 invoices) was held out untouched from prompt/heuristic tuning.",
            "- **Demo mode:** Default CI/eval runs use `DemoLLMProvider` ($0.00 cost) for deterministic reproducibility; plug `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GOOGLE_API_KEY` and `LLM_PROVIDER` to benchmark external frontier models.",
            "- **OCR dependency:** On hosts without the `tesseract` binary installed (standard inside Docker worker image), scanned bitmap PDFs have empty text and correctly route to `needs_review` rather than silently auto-approving.",
            "",
        ]
    )

    RESULTS_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote measured evaluation results to {RESULTS_PATH}")


if __name__ == "__main__":
    main()
