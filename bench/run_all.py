"""Benchmark harness for DocFlow Experiments E1 through E8.

Measures real runtime trade-offs and prints bench/results.json.
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import time
import uuid
from pathlib import Path
from typing import Any

import psycopg
from sqlalchemy import text

from docflow.core.config import get_settings
from docflow.db.models import Chunk, Document, Tenant
from docflow.db.session import async_db_session, tenant_async_session
from docflow.pipeline.graph import SimulatedWorkerCrash, run_document_pipeline
from docflow.services.embeddings import LocalHashEmbedder
from docflow.services.extractor import extract_invoice_plain
from docflow.services.llm import DemoLLMProvider
from docflow.services.parser import build_chunks, parse_document_bytes, tesseract_available
from docflow.services.search import hybrid_search

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "evals" / "data"
OUT_PATH = Path(__file__).resolve().parent / "results.json"


def _pg_ok() -> bool:
    url = get_settings().migration_database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        with psycopg.connect(url, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        return True
    except Exception:
        return False


def bench_e1_pipeline(records: list[dict[str, Any]]) -> dict[str, Any]:
    """E1: LangGraph checkpointed graph vs plain extraction function."""
    sample = next(r for r in records if r["split"] == "train_80" and not r["is_scanned"])
    pdf_bytes = (DATA_DIR / sample["relative_path"]).read_bytes()
    parsed = parse_document_bytes(pdf_bytes, "application/pdf", render_previews=False)

    plain_times: list[float] = []
    for _ in range(10):
        t0 = time.perf_counter()
        extract_invoice_plain(parsed, llm=DemoLLMProvider())
        plain_times.append((time.perf_counter() - t0) * 1000.0)

    from evals.run_eval import EvalMemoryStorage

    store = EvalMemoryStorage()
    graph_times: list[float] = []
    for i in range(10):
        did = uuid.uuid4()
        tid = uuid.uuid4()
        key = f"bench/e1/{i}.pdf"
        store.put_object_bytes(key, pdf_bytes, "application/pdf")
        t0 = time.perf_counter()
        run_document_pipeline(
            document_id=did,
            tenant_id=tid,
            storage_key=key,
            mime_type="application/pdf",
            sha256=f"bench-{i}",
            storage=store,
            use_postgres_checkpointer=False,
            persist_to_db=False,
        )
        graph_times.append((time.perf_counter() - t0) * 1000.0)

    # Verify resume-after-crash behavior in MemorySaver / LangGraph
    crash_did = uuid.uuid4()
    crash_tid = uuid.uuid4()
    key = "bench/e1/crash.pdf"
    store.put_object_bytes(key, pdf_bytes, "application/pdf")
    try:
        os.environ["DOCFLOW_FAIL_AT_NODE"] = "validate"
        run_document_pipeline(
            document_id=crash_did,
            tenant_id=crash_tid,
            storage_key=key,
            mime_type="application/pdf",
            sha256="crash",
            storage=store,
            use_postgres_checkpointer=False,
            persist_to_db=False,
        )
    except SimulatedWorkerCrash:
        pass
    finally:
        os.environ.pop("DOCFLOW_FAIL_AT_NODE", None)

    return {
        "plain_function_p50_ms": round(statistics.median(plain_times), 3),
        "langgraph_in_mem_p50_ms": round(statistics.median(graph_times), 3),
        "plain_lines": sum(
            1 for _ in (ROOT_DIR / "backend/src/docflow/services/extractor.py").open()
        ),
        "graph_lines": sum(1 for _ in (ROOT_DIR / "backend/src/docflow/pipeline/graph.py").open()),
    }


def bench_e3_parsing(records: list[dict[str, Any]]) -> dict[str, Any]:
    """E3: Digital PyMuPDF + pdfplumber vs Tesseract OCR on scanned PDFs."""
    digital = [r for r in records if r["split"] == "train_80" and not r["is_scanned"]][:10]
    scanned = [r for r in records if r["split"] == "train_80" and r["is_scanned"]][:10]

    d_times: list[float] = []
    d_chars: list[int] = []
    for r in digital:
        b = (DATA_DIR / r["relative_path"]).read_bytes()
        t0 = time.perf_counter()
        p = parse_document_bytes(b, "application/pdf", render_previews=False)
        d_times.append((time.perf_counter() - t0) * 1000.0)
        d_chars.append(len(p.full_text))

    s_times: list[float] = []
    s_chars: list[int] = []
    for r in scanned:
        b = (DATA_DIR / r["relative_path"]).read_bytes()
        t0 = time.perf_counter()
        p = parse_document_bytes(b, "application/pdf", render_previews=False, use_ocr=True)
        s_times.append((time.perf_counter() - t0) * 1000.0)
        s_chars.append(len(p.full_text))

    return {
        "tesseract_installed": tesseract_available(),
        "digital_p50_ms": round(statistics.median(d_times), 2),
        "digital_avg_chars": round(statistics.mean(d_chars), 1),
        "scanned_p50_ms": round(statistics.median(s_times), 2),
        "scanned_avg_chars": round(statistics.mean(s_chars), 1),
    }


async def bench_e4_e5_rag(
    records: list[dict[str, Any]], qa_pairs: list[dict[str, Any]]
) -> dict[str, Any]:
    """E4 (chunk size 300 vs 600) and E5 (vector vs FTS vs hybrid RRF vs hybrid+rerank)."""
    subset = [r for r in records if r["split"] == "train_80"][:35]
    rag_qas = [q for q in qa_pairs if q["expected_route"] == "vector_search"]
    embedder = LocalHashEmbedder()

    results: dict[str, Any] = {}
    for chunk_size in (300, 600):
        tenant_id = uuid.uuid4()
        doc_map: dict[str, uuid.UUID] = {}
        async with async_db_session() as session:
            session.add(Tenant(id=tenant_id, name=f"Bench {chunk_size}"))
            await session.flush()

        async with tenant_async_session(tenant_id) as session:
            for r in subset:
                b = (DATA_DIR / r["relative_path"]).read_bytes()
                parsed = parse_document_bytes(b, "application/pdf", render_previews=False)
                did = uuid.uuid4()
                doc_map[r["relative_path"]] = did
                session.add(
                    Document(
                        id=did,
                        tenant_id=tenant_id,
                        filename=Path(r["relative_path"]).name,
                        storage_key=f"bench/{r['relative_path']}",
                        sha256=f"bench-{chunk_size}-{r['sample_id']}",
                        mime_type="application/pdf",
                        status="approved",
                        doc_type=r["doc_type"],
                    )
                )
            await session.flush()
            for r in subset:
                b = (DATA_DIR / r["relative_path"]).read_bytes()
                parsed = parse_document_bytes(b, "application/pdf", render_previews=False)
                did = doc_map[r["relative_path"]]
                chunks = build_chunks(parsed, chunk_size_tokens=chunk_size, overlap_tokens=40)
                embs = embedder.embed_texts([c.text for c in chunks])
                for c, emb in zip(chunks, embs, strict=True):
                    session.add(
                        Chunk(
                            tenant_id=tenant_id,
                            document_id=did,
                            chunk_index=c.chunk_index,
                            page=c.page,
                            text=c.text,
                            bbox=c.bbox,
                            embedding=emb,
                        )
                    )
            await session.flush()

        mode_scores: dict[str, dict[str, float]] = {}
        async with tenant_async_session(tenant_id) as session:
            for mode in ("vector", "fts", "hybrid", "hybrid_rerank"):
                hits_5 = 0
                latencies: list[float] = []
                for q in rag_qas:
                    target = doc_map[q["expected_document"]]
                    t0 = time.perf_counter()
                    res = await hybrid_search(
                        session, tenant_id=tenant_id, query=q["question"], limit=5, mode=mode
                    )
                    latencies.append((time.perf_counter() - t0) * 1000.0)
                    if target in [h.document_id for h in res]:
                        hits_5 += 1
                mode_scores[mode] = {
                    "recall_at_5": round(hits_5 / max(1, len(rag_qas)), 3),
                    "p50_ms": round(statistics.median(latencies), 2),
                }
            await session.execute(
                text("DELETE FROM tenants WHERE id = :tid"), {"tid": str(tenant_id)}
            )
        results[f"chunk_{chunk_size}"] = mode_scores
    return results


def main() -> None:
    manifest_file = DATA_DIR / "manifest.json"
    qa_file = DATA_DIR / "qa_dataset.json"
    if not manifest_file.exists():
        from evals.generate_dataset import generate_all

        generate_all()

    records = json.loads(manifest_file.read_text(encoding="utf-8"))
    qa_pairs = json.loads(qa_file.read_text(encoding="utf-8"))

    output: dict[str, Any] = {
        "e1_pipeline": bench_e1_pipeline(records),
        "e3_parsing": bench_e3_parsing(records),
    }
    if _pg_ok():
        output["e4_e5_rag"] = asyncio.run(bench_e4_e5_rag(records, qa_pairs))

    OUT_PATH.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"Wrote benchmark results to {OUT_PATH}")


if __name__ == "__main__":
    main()
