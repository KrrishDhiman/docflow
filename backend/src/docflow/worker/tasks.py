"""Celery tasks for durable document processing and webhook delivery."""

from __future__ import annotations

import threading
import uuid
from typing import Any

from celery.exceptions import MaxRetriesExceededError, Retry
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


def _renew_lock_loop(lock: Any, stop_event: threading.Event, ttl: int) -> None:
    """Periodically renew the Redis lease lock while this worker is alive."""
    interval = max(1.0, ttl / 3.0)
    while not stop_event.wait(interval):
        try:
            if not lock.extend(ttl, replace_ttl=True):
                break
        except Exception:
            break


def _mark_failed_sync(
    *,
    tenant_uuid: uuid.UUID,
    doc_uuid: uuid.UUID,
    document_id: str,
    job_id: str | None,
    error_message: str,
) -> None:
    """Persist terminal 'failed' state for both Document and Job when retries are exhausted."""
    trimmed = error_message[:1000]
    delivery_ids: list[uuid.UUID] = []
    with tenant_sync_session(tenant_uuid) as session:
        failed_doc = session.execute(
            select(Document).where(Document.id == doc_uuid)
        ).scalar_one_or_none()
        if failed_doc is not None:
            failed_doc.status = "failed"
            failed_doc.error = trimmed
        if job_id:
            failed_job = session.execute(
                select(Job).where(Job.id == uuid.UUID(job_id))
            ).scalar_one_or_none()
            if failed_job is not None:
                failed_job.status = "failed"
                failed_job.last_error = trimmed
        delivery_ids = create_deliveries_sync(
            session,
            tenant_id=tenant_uuid,
            event_type="document.failed",
            event_id=f"doc:{doc_uuid}:failed:{job_id or 'manual'}",
            payload={"document_id": document_id, "error": error_message[:500]},
        )
    for did in delivery_ids:
        deliver_webhook_task.delay(str(did), str(tenant_uuid))


@celery_app.task(  # type: ignore[untyped-decorator]
    bind=True,
    name="docflow.process_document",
    max_retries=3,
    default_retry_delay=4,
)
def process_document_task(
    self: Any,
    document_id: str,
    tenant_id: str,
    job_id: str | None = None,
    force_reprocess: bool = False,
) -> dict[str, Any]:
    """Process a document through the checkpointed LangGraph pipeline."""
    runtime_settings = get_settings()
    doc_uuid = uuid.UUID(document_id)
    tenant_uuid = uuid.UUID(tenant_id)
    redis_client = Redis.from_url(runtime_settings.redis_url)
    lock_key = f"docflow:lock:doc:{document_id}"
    lock_ttl = max(5, int(runtime_settings.worker_lock_ttl_seconds))
    blocking_timeout = max(1, int(runtime_settings.worker_lock_blocking_timeout_seconds))
    lock = redis_client.lock(lock_key, timeout=lock_ttl, blocking_timeout=blocking_timeout)
    acquired = False
    stop_heartbeat = threading.Event()
    heartbeat_thread: threading.Thread | None = None
    retries = int(getattr(self.request, "retries", 0))
    max_retries = int(self.max_retries)

    acquired = bool(lock.acquire(blocking=True))
    if not acquired:
        lock_exc = RuntimeError("Document lock busy while previous worker lease is active")
        try:
            if retries < max_retries:
                if job_id:
                    with tenant_sync_session(tenant_uuid) as session:
                        job = session.execute(
                            select(Job).where(Job.id == uuid.UUID(job_id))
                        ).scalar_one_or_none()
                        if job is not None:
                            job.last_error = str(lock_exc)[:1000]
                countdown = min(30, 2 ** (retries + 2))
                try:
                    raise self.retry(countdown=countdown, exc=lock_exc)
                except MaxRetriesExceededError:
                    pass
            _mark_failed_sync(
                tenant_uuid=tenant_uuid,
                doc_uuid=doc_uuid,
                document_id=document_id,
                job_id=job_id,
                error_message=str(lock_exc),
            )
            raise lock_exc
        finally:
            redis_client.close()

    try:
        heartbeat_thread = threading.Thread(
            target=_renew_lock_loop,
            args=(lock, stop_heartbeat, lock_ttl),
            daemon=True,
        )
        heartbeat_thread.start()

        prior_attempts = 0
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
                    prior_attempts = int(job.attempts)
                    job.status = "running"
                    job.attempts += 1
                    job.celery_task_id = self.request.id

        # If this job was already started before a crash/retry, preserve checkpoints instead of wiping them.
        effective_force_reprocess = bool(force_reprocess and retries == 0 and prior_attempts == 0)

        outcome = run_document_pipeline(
            document_id=doc_uuid,
            tenant_id=tenant_uuid,
            storage_key=storage_key,
            mime_type=mime_type,
            sha256=sha256,
            force_reprocess=effective_force_reprocess,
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

    except Retry:
        raise
    except Exception as exc:
        logger.error("process_document_failed", document_id=document_id, error=str(exc))
        if retries < max_retries:
            with tenant_sync_session(tenant_uuid) as session:
                if job_id:
                    job = session.execute(
                        select(Job).where(Job.id == uuid.UUID(job_id))
                    ).scalar_one_or_none()
                    if job is not None:
                        job.last_error = str(exc)[:1000]
            try:
                raise self.retry(exc=exc, countdown=2 ** (retries + 1)) from exc
            except MaxRetriesExceededError:
                pass

        _mark_failed_sync(
            tenant_uuid=tenant_uuid,
            doc_uuid=doc_uuid,
            document_id=document_id,
            job_id=job_id,
            error_message=str(exc),
        )
        raise
    finally:
        stop_heartbeat.set()
        if heartbeat_thread is not None:
            heartbeat_thread.join(timeout=1.0)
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
