"""Celery tasks for durable document processing and webhook delivery."""

from __future__ import annotations

import uuid
from typing import Any

from redis import Redis
from sqlalchemy import select

from docflow.core.config import get_settings
from docflow.core.logging import configure_logging, get_logger
from docflow.db.models import Document, Job
from docflow.db.session import tenant_sync_session
from docflow.pipeline.graph import run_document_pipeline
from docflow.services.webhooks import create_deliveries_sync, deliver_single_webhook
from docflow.worker.celery_app import celery_app

settings = get_settings()
configure_logging(settings)
logger = get_logger(__name__)


@celery_app.task(  # type: ignore[untyped-decorator]
    bind=True,
    name="docflow.process_document",
    max_retries=3,
    default_retry_delay=2,
)
def process_document_task(
    self: Any,
    document_id: str,
    tenant_id: str,
    job_id: str | None = None,
    force_reprocess: bool = False,
) -> dict[str, Any]:
    """Process a document through the checkpointed LangGraph pipeline."""
    doc_uuid = uuid.UUID(document_id)
    tenant_uuid = uuid.UUID(tenant_id)
    redis_client = Redis.from_url(settings.redis_url)
    lock_key = f"docflow:lock:doc:{document_id}"
    lock = redis_client.lock(lock_key, timeout=180, blocking_timeout=5)
    acquired = lock.acquire(blocking=True)
    if not acquired:
        raise self.retry(countdown=3, exc=RuntimeError("Document lock busy"))

    try:
        with tenant_sync_session(tenant_uuid) as session:
            doc = session.execute(select(Document).where(Document.id == doc_uuid)).scalar_one()
            doc.status = "processing"
            storage_key = doc.storage_key
            mime_type = doc.mime_type
            sha256 = doc.sha256 or ""

            if job_id:
                job = session.execute(
                    select(Job).where(Job.id == uuid.UUID(job_id))
                ).scalar_one_or_none()
                if job is not None:
                    job.status = "running"
                    job.attempts += 1
                    job.celery_task_id = self.request.id

        outcome = run_document_pipeline(
            document_id=doc_uuid,
            tenant_id=tenant_uuid,
            storage_key=storage_key,
            mime_type=mime_type,
            sha256=sha256,
            force_reprocess=force_reprocess,
            use_postgres_checkpointer=True,
        )

        with tenant_sync_session(tenant_uuid) as session:
            if job_id:
                job = session.execute(
                    select(Job).where(Job.id == uuid.UUID(job_id))
                ).scalar_one_or_none()
                if job is not None:
                    job.status = "succeeded"
                    job.last_error = None

        return {
            "document_id": document_id,
            "status": outcome.get("final_status", "needs_review"),
            "cache_hit": bool(outcome.get("cache_hit", False)),
        }

    except Exception as exc:
        logger.error("process_document_failed", document_id=document_id, error=str(exc))
        retries = int(getattr(self.request, "retries", 0))
        if retries < int(self.max_retries):
            with tenant_sync_session(tenant_uuid) as session:
                if job_id:
                    job = session.execute(
                        select(Job).where(Job.id == uuid.UUID(job_id))
                    ).scalar_one_or_none()
                    if job is not None:
                        job.last_error = str(exc)[:1000]
            raise self.retry(exc=exc, countdown=2 ** (retries + 1)) from exc

        # Dead-letter final failure state
        delivery_ids: list[uuid.UUID] = []
        with tenant_sync_session(tenant_uuid) as session:
            failed_doc = session.execute(
                select(Document).where(Document.id == doc_uuid)
            ).scalar_one_or_none()
            if failed_doc is not None:
                failed_doc.status = "failed"
                failed_doc.error = str(exc)[:1000]
            if job_id:
                failed_job = session.execute(
                    select(Job).where(Job.id == uuid.UUID(job_id))
                ).scalar_one_or_none()
                if failed_job is not None:
                    failed_job.status = "dead_letter"
                    failed_job.last_error = str(exc)[:1000]
            delivery_ids = create_deliveries_sync(
                session,
                tenant_id=tenant_uuid,
                event_type="document.failed",
                event_id=f"doc:{doc_uuid}:failed:{job_id or 'manual'}",
                payload={"document_id": document_id, "error": str(exc)[:500]},
            )
        for did in delivery_ids:
            deliver_webhook_task.delay(str(did), tenant_id)
        raise
    finally:
        if acquired:
            try:
                lock.release()
            except Exception:
                pass
        redis_client.close()


@celery_app.task(  # type: ignore[untyped-decorator]
    bind=True,
    name="docflow.deliver_webhook",
    max_retries=5,
    default_retry_delay=2,
)
def deliver_webhook_task(self: Any, delivery_id: str, tenant_id: str) -> dict[str, Any]:
    """Deliver a single signed webhook event with exponential backoff retries."""
    d_uuid = uuid.UUID(delivery_id)
    t_uuid = uuid.UUID(tenant_id)
    with tenant_sync_session(t_uuid) as session:
        delivered, should_retry = deliver_single_webhook(session, delivery_id=d_uuid)

    if should_retry:
        retries = int(getattr(self.request, "retries", 0))
        raise self.retry(countdown=2 ** (retries + 1))

    return {"delivery_id": delivery_id, "delivered": delivered}
