"""LangGraph durable document-processing pipeline with PostgresSaver checkpoints."""

from __future__ import annotations

import os
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal, TypedDict

import psycopg
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from psycopg.rows import dict_row
from sqlalchemy import func, select

from docflow.core.config import Settings, get_settings
from docflow.core.logging import get_logger
from docflow.db.models import AuditLog, Chunk, Document, Extraction, LineItem, Tenant
from docflow.db.session import tenant_sync_session
from docflow.schemas.extraction import ExtractionPayloadSchema
from docflow.services.embeddings import EmbeddingProviderProtocol, get_embedding_provider
from docflow.services.extractor import (
    calibrate_confidences,
    normalize_payload,
    should_auto_approve,
    validate_extraction,
)
from docflow.services.llm import LLMProviderProtocol, get_llm_provider
from docflow.services.parser import (
    ParsedDocument,
    ParsedPage,
    WordBox,
    build_chunks,
    match_field_bboxes,
    parse_document_bytes,
)
from docflow.services.storage import StorageProtocol, get_storage
from docflow.services.webhooks import create_deliveries_sync

logger = get_logger(__name__)


class SimulatedWorkerCrash(RuntimeError):
    """Raised intentionally in fault-injection tests to simulate mid-pipeline worker death."""


class DocFlowState(TypedDict, total=False):
    document_id: str
    tenant_id: str
    storage_key: str
    mime_type: str
    sha256: str
    prompt_version: str
    force_reprocess: bool

    full_text: str
    page_count: int
    any_scanned: bool
    ocr_used: bool
    tables: list[list[list[str]]]
    chunks_data: list[dict[str, Any]]
    words_data: list[dict[str, Any]]

    doc_type: str
    extraction_payload: dict[str, Any] | None
    validation_errors: list[str]
    repair_attempts: int
    confidences: dict[str, float]
    field_bboxes: dict[str, Any]
    final_status: str

    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int
    model: str
    cache_hit: bool
    completed_steps: list[str]


def _maybe_fail(node_name: str) -> None:
    target = os.getenv("DOCFLOW_FAIL_AT_NODE", "").strip()
    if target and target == node_name:
        raise SimulatedWorkerCrash(f"Simulated worker crash at node '{node_name}'")


def _check_tenant_budget_sync(tenant_id: uuid.UUID, settings: Settings) -> None:
    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    with tenant_sync_session(tenant_id) as session:
        tenant = session.execute(select(Tenant).where(Tenant.id == tenant_id)).scalar_one()
        spent = session.execute(
            select(func.coalesce(func.sum(Extraction.cost_usd), 0)).where(
                Extraction.tenant_id == tenant_id,
                Extraction.created_at >= month_start,
            )
        ).scalar_one()
        if Decimal(str(spent)) >= Decimal(str(tenant.monthly_budget_usd)):
            raise RuntimeError("Tenant monthly LLM spend budget exceeded")


def build_docflow_graph(
    *,
    settings: Settings | None = None,
    llm: LLMProviderProtocol | None = None,
    storage: StorageProtocol | None = None,
    embedder: EmbeddingProviderProtocol | None = None,
    checkpointer: Any = None,
    dispatch_webhooks: bool = True,
    persist_to_db: bool = True,
) -> Any:
    """Compile the LangGraph document processing graph with the provided checkpointer."""
    cfg = settings or get_settings()
    llm_provider = llm or get_llm_provider(cfg)
    storage_svc = storage or get_storage()
    emb_provider = embedder or get_embedding_provider(cfg)

    def node_parse(state: DocFlowState) -> DocFlowState:
        _maybe_fail("parse")
        t0 = time.perf_counter()
        doc_id = uuid.UUID(state["document_id"])
        tenant_id = uuid.UUID(state["tenant_id"])

        raw_bytes = storage_svc.get_object_bytes(state["storage_key"])
        parsed = parse_document_bytes(raw_bytes, state["mime_type"], render_previews=True)

        # Store rendered page PNGs in object storage for fast review-screen previews
        if persist_to_db:
            for page in parsed.pages:
                if page.preview_png:
                    page_key = (
                        f"tenants/{tenant_id}/documents/{doc_id}/pages/page_{page.page_number}.png"
                    )
                    storage_svc.put_object_bytes(page_key, page.preview_png, "image/png")

        chunks = build_chunks(parsed, chunk_size_tokens=300, overlap_tokens=40)
        words_serialized = [
            {"page": w.page, "text": w.text, "bbox": w.bbox} for p in parsed.pages for w in p.words
        ]
        tables = [t for p in parsed.pages for t in p.tables]
        steps = list(state.get("completed_steps", []))
        steps.append("parse")

        return {
            "full_text": parsed.full_text,
            "page_count": parsed.page_count,
            "any_scanned": parsed.any_scanned,
            "ocr_used": parsed.ocr_used,
            "tables": tables,
            "chunks_data": [
                {"chunk_index": c.chunk_index, "page": c.page, "text": c.text, "bbox": c.bbox}
                for c in chunks
            ],
            "words_data": words_serialized,
            "latency_ms": state.get("latency_ms", 0)
            + max(1, int((time.perf_counter() - t0) * 1000)),
            "completed_steps": steps,
        }

    def node_classify(state: DocFlowState) -> DocFlowState:
        _maybe_fail("classify")
        tenant_id = uuid.UUID(state["tenant_id"])
        sha256 = state.get("sha256", "")
        prompt_ver = state.get("prompt_version", cfg.prompt_version)

        # Idempotent cache: reuse prior result for identical (tenant_id, sha256, prompt_version)
        if persist_to_db and sha256 and not state.get("force_reprocess", False):
            with tenant_sync_session(tenant_id) as session:
                cached = session.execute(
                    select(Extraction, Document)
                    .join(Document, Document.id == Extraction.document_id)
                    .where(
                        Document.tenant_id == tenant_id,
                        Document.sha256 == sha256,
                        Extraction.prompt_version == prompt_ver,
                        Extraction.status.in_(["approved", "needs_review"]),
                    )
                    .order_by(Extraction.created_at.desc())
                    .limit(1)
                ).first()
                if cached is not None:
                    ext_row, doc_row = cached[0], cached[1]
                    steps = list(state.get("completed_steps", []))
                    steps.append("classify:cache_hit")
                    return {
                        "doc_type": doc_row.doc_type,
                        "extraction_payload": {
                            "fields": ext_row.fields,
                            "confidences": ext_row.confidences,
                        },
                        "confidences": dict(ext_row.confidences),
                        "validation_errors": list(ext_row.validation_errors),
                        "field_bboxes": dict(ext_row.field_bboxes),
                        "repair_attempts": int(ext_row.repair_attempts),
                        "model": ext_row.model,
                        "tokens_in": 0,
                        "tokens_out": 0,
                        "cost_usd": 0.0,
                        "cache_hit": True,
                        "completed_steps": steps,
                    }

        if persist_to_db:
            _check_tenant_budget_sync(tenant_id, cfg)
        cls_res, meta = llm_provider.classify(state.get("full_text", ""))
        steps = list(state.get("completed_steps", []))
        steps.append("classify")
        return {
            "doc_type": cls_res.doc_type,
            "tokens_in": state.get("tokens_in", 0) + meta.tokens_in,
            "tokens_out": state.get("tokens_out", 0) + meta.tokens_out,
            "cost_usd": round(state.get("cost_usd", 0.0) + meta.cost_usd, 6),
            "latency_ms": state.get("latency_ms", 0) + meta.latency_ms,
            "cache_hit": False,
            "completed_steps": steps,
        }

    def route_after_classify(state: DocFlowState) -> Literal["extract", "route"]:
        if state.get("cache_hit"):
            return "route"
        return "extract"

    def node_extract(state: DocFlowState) -> DocFlowState:
        _maybe_fail("extract")
        payload, meta = llm_provider.extract(
            state.get("full_text", ""),
            tables=state.get("tables") or [],
        )
        steps = list(state.get("completed_steps", []))
        steps.append("extract")
        return {
            "extraction_payload": normalize_payload(payload).model_dump(),
            "model": meta.model,
            "prompt_version": meta.prompt_version,
            "tokens_in": state.get("tokens_in", 0) + meta.tokens_in,
            "tokens_out": state.get("tokens_out", 0) + meta.tokens_out,
            "cost_usd": round(state.get("cost_usd", 0.0) + meta.cost_usd, 6),
            "latency_ms": state.get("latency_ms", 0) + meta.latency_ms,
            "repair_attempts": 0,
            "completed_steps": steps,
        }

    def node_validate(state: DocFlowState) -> DocFlowState:
        _maybe_fail("validate")
        payload = ExtractionPayloadSchema.model_validate(state["extraction_payload"])
        errors = validate_extraction(payload)
        steps = list(state.get("completed_steps", []))
        steps.append("validate")
        return {
            "validation_errors": errors,
            "completed_steps": steps,
        }

    def route_after_validate(state: DocFlowState) -> Literal["repair", "route"]:
        errors = state.get("validation_errors", [])
        repairs = state.get("repair_attempts", 0)
        cost = state.get("cost_usd", 0.0)
        if errors and repairs < 2 and cost < cfg.doc_cost_cap_usd:
            return "repair"
        return "route"

    def node_repair(state: DocFlowState) -> DocFlowState:
        _maybe_fail("repair")
        prev = ExtractionPayloadSchema.model_validate(state["extraction_payload"])
        errors = state.get("validation_errors", [])
        repaired, meta = llm_provider.repair(
            state.get("full_text", ""),
            prev,
            errors,
            tables=state.get("tables") or [],
        )
        steps = list(state.get("completed_steps", []))
        steps.append("repair")
        return {
            "extraction_payload": normalize_payload(repaired).model_dump(),
            "repair_attempts": state.get("repair_attempts", 0) + 1,
            "tokens_in": state.get("tokens_in", 0) + meta.tokens_in,
            "tokens_out": state.get("tokens_out", 0) + meta.tokens_out,
            "cost_usd": round(state.get("cost_usd", 0.0) + meta.cost_usd, 6),
            "latency_ms": state.get("latency_ms", 0) + meta.latency_ms,
            "completed_steps": steps,
        }

    def node_route(state: DocFlowState) -> DocFlowState:
        _maybe_fail("route")
        doc_id = uuid.UUID(state["document_id"])
        tenant_id = uuid.UUID(state["tenant_id"])
        payload = ExtractionPayloadSchema.model_validate(state["extraction_payload"])
        errors = list(state.get("validation_errors", []))

        if state.get("cache_hit") and state.get("confidences"):
            confidences = dict(state["confidences"])
        else:
            confidences = calibrate_confidences(
                payload,
                errors,
                any_scanned=bool(state.get("any_scanned", False)),
            )

        approved = should_auto_approve(
            doc_type=state.get("doc_type", "invoice"),
            validation_errors=errors,
            confidences=confidences,
            threshold=cfg.auto_approve_threshold,
        )
        final_status = "approved" if approved else "needs_review"

        # Match field bounding boxes from parsed words
        if state.get("field_bboxes") and state.get("cache_hit"):
            field_bboxes = dict(state["field_bboxes"])
        else:
            pages_map: dict[int, list[WordBox]] = {}
            for wd in state.get("words_data", []):
                pno = int(wd["page"])
                pages_map.setdefault(pno, []).append(
                    WordBox(text=str(wd["text"]), page=pno, bbox=[float(x) for x in wd["bbox"]])
                )
            reconstructed = ParsedDocument(
                pages=[
                    ParsedPage(
                        page_number=pno,
                        width=1.0,
                        height=1.0,
                        text="",
                        words=words,
                    )
                    for pno, words in sorted(pages_map.items())
                ],
                full_text=state.get("full_text", ""),
                page_count=int(state.get("page_count", 1)),
                any_scanned=bool(state.get("any_scanned", False)),
                ocr_used=bool(state.get("ocr_used", False)),
            )
            field_bboxes = match_field_bboxes(reconstructed, payload.fields.model_dump())

        if not persist_to_db:
            steps = list(state.get("completed_steps", []))
            steps.append("route")
            return {
                "confidences": confidences,
                "field_bboxes": field_bboxes,
                "final_status": final_status,
                "completed_steps": steps,
            }

        chunks_raw = state.get("chunks_data", [])
        embeddings = (
            emb_provider.embed_texts([str(c["text"]) for c in chunks_raw]) if chunks_raw else []
        )

        delivery_ids: list[uuid.UUID] = []
        with tenant_sync_session(tenant_id) as session:
            doc = session.execute(select(Document).where(Document.id == doc_id)).scalar_one()
            doc.page_count = int(state.get("page_count", 1))
            doc.doc_type = state.get("doc_type", "invoice")
            doc.status = final_status
            doc.error = None

            # Determine next extraction version
            latest_ver = session.execute(
                select(func.coalesce(func.max(Extraction.version), 0)).where(
                    Extraction.document_id == doc_id
                )
            ).scalar_one()
            next_version = int(latest_ver) + 1

            extraction = Extraction(
                tenant_id=tenant_id,
                document_id=doc_id,
                version=next_version,
                status=final_status,
                fields=payload.fields.model_dump(),
                confidences=confidences,
                field_bboxes=field_bboxes,
                validation_errors=errors,
                model=state.get("model", "demo"),
                prompt_version=state.get("prompt_version", cfg.prompt_version),
                tokens_in=int(state.get("tokens_in", 0)),
                tokens_out=int(state.get("tokens_out", 0)),
                cost_usd=Decimal(str(state.get("cost_usd", 0.0))),
                latency_ms=int(state.get("latency_ms", 0)),
                repair_attempts=int(state.get("repair_attempts", 0)),
            )
            session.add(extraction)
            session.flush()

            for idx, item in enumerate(payload.fields.line_items):
                session.add(
                    LineItem(
                        tenant_id=tenant_id,
                        extraction_id=extraction.id,
                        line_index=idx,
                        description=item.description,
                        quantity=Decimal(str(item.quantity)),
                        unit_price=Decimal(str(item.unit_price)),
                        amount=Decimal(str(item.amount)),
                    )
                )

            # Replace chunks for this document idempotently
            existing_chunks = (
                session.execute(select(Chunk).where(Chunk.document_id == doc_id)).scalars().all()
            )
            for old_c in existing_chunks:
                session.delete(old_c)

            for idx, c in enumerate(chunks_raw):
                session.add(
                    Chunk(
                        tenant_id=tenant_id,
                        document_id=doc_id,
                        chunk_index=int(c["chunk_index"]),
                        page=int(c["page"]),
                        text=str(c["text"]),
                        bbox=dict(c["bbox"]),
                        embedding=embeddings[idx] if idx < len(embeddings) else None,
                    )
                )

            session.add(
                AuditLog(
                    tenant_id=tenant_id,
                    actor_id=None,
                    action=f"document.processed.{final_status}",
                    entity="document",
                    entity_id=str(doc_id),
                    metadata_json={
                        "extraction_id": str(extraction.id),
                        "cache_hit": bool(state.get("cache_hit", False)),
                        "repair_attempts": int(state.get("repair_attempts", 0)),
                    },
                )
            )

            event_type = f"document.{final_status}"
            delivery_ids = create_deliveries_sync(
                session,
                tenant_id=tenant_id,
                event_type=event_type,
                event_id=f"doc:{doc_id}:v{next_version}:{final_status}",
                payload={
                    "document_id": str(doc_id),
                    "extraction_id": str(extraction.id),
                    "status": final_status,
                    "fields": payload.fields.model_dump(),
                },
            )

        if delivery_ids and dispatch_webhooks:
            try:
                from docflow.worker.tasks import deliver_webhook_task

                for did in delivery_ids:
                    deliver_webhook_task.apply_async(args=[str(did), str(tenant_id)], retry=False)
            except Exception as exc:
                logger.warning("webhook_enqueue_skipped", error=str(exc))

        steps = list(state.get("completed_steps", []))
        steps.append("route")
        return {
            "confidences": confidences,
            "field_bboxes": field_bboxes,
            "final_status": final_status,
            "completed_steps": steps,
        }

    builder = StateGraph(DocFlowState)
    builder.add_node("parse", node_parse)
    builder.add_node("classify", node_classify)
    builder.add_node("extract", node_extract)
    builder.add_node("validate", node_validate)
    builder.add_node("repair", node_repair)
    builder.add_node("route", node_route)

    builder.add_edge(START, "parse")
    builder.add_edge("parse", "classify")
    builder.add_conditional_edges(
        "classify", route_after_classify, {"extract": "extract", "route": "route"}
    )
    builder.add_edge("extract", "validate")
    builder.add_conditional_edges(
        "validate", route_after_validate, {"repair": "repair", "route": "route"}
    )
    builder.add_edge("repair", "validate")
    builder.add_edge("route", END)

    return builder.compile(checkpointer=checkpointer or MemorySaver())


def run_document_pipeline(
    *,
    document_id: uuid.UUID,
    tenant_id: uuid.UUID,
    storage_key: str,
    mime_type: str,
    sha256: str,
    force_reprocess: bool = False,
    settings: Settings | None = None,
    llm: LLMProviderProtocol | None = None,
    storage: StorageProtocol | None = None,
    embedder: EmbeddingProviderProtocol | None = None,
    use_postgres_checkpointer: bool = True,
    dispatch_webhooks: bool = True,
    persist_to_db: bool = True,
) -> DocFlowState:
    """Execute or resume the LangGraph document pipeline with document_id as thread_id."""
    cfg = settings or get_settings()
    thread_id = str(document_id)
    run_config: dict[str, Any] = {"configurable": {"thread_id": thread_id}}

    initial_state: DocFlowState = {
        "document_id": str(document_id),
        "tenant_id": str(tenant_id),
        "storage_key": storage_key,
        "mime_type": mime_type,
        "sha256": sha256,
        "prompt_version": cfg.prompt_version,
        "force_reprocess": force_reprocess,
        "completed_steps": [],
    }

    if use_postgres_checkpointer:
        conn_str = cfg.checkpoint_database_url
        if conn_str.startswith("postgresql+psycopg://"):
            conn_str = conn_str.replace("postgresql+psycopg://", "postgresql://", 1)
        with psycopg.connect(conn_str, autocommit=True, row_factory=dict_row) as conn:
            checkpointer = PostgresSaver(conn)
            if force_reprocess:
                checkpointer.delete_thread(thread_id)
            graph = build_docflow_graph(
                settings=cfg,
                llm=llm,
                storage=storage,
                embedder=embedder,
                checkpointer=checkpointer,
                dispatch_webhooks=dispatch_webhooks,
                persist_to_db=persist_to_db,
            )
            snapshot = graph.get_state(run_config)
            if snapshot and snapshot.next and not force_reprocess:
                logger.info(
                    "resuming_pipeline_from_checkpoint",
                    document_id=thread_id,
                    next_nodes=list(snapshot.next),
                )
                result: DocFlowState = graph.invoke(None, config=run_config)
                return result
            result = graph.invoke(initial_state, config=run_config)
            return result

    graph = build_docflow_graph(
        settings=cfg,
        llm=llm,
        storage=storage,
        embedder=embedder,
        checkpointer=MemorySaver(),
        dispatch_webhooks=dispatch_webhooks,
        persist_to_db=persist_to_db,
    )
    result = graph.invoke(initial_state, config=run_config)
    return result
