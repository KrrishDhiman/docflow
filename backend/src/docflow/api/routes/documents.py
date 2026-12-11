"""Document lifecycle endpoints: presigned uploads, duplicate check, listing, SSE, and export."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from docflow.api.deps import Principal, get_tenant_db, require_roles
from docflow.core.config import Settings, get_settings
from docflow.core.logging import get_logger
from docflow.core.rate_limit import get_rate_limiter
from docflow.db.models import AuditLog, Document, Extraction, Job
from docflow.db.session import tenant_async_session
from docflow.schemas.documents import (
    DocumentListResponse,
    DocumentOut,
    FileUrlResponse,
    ReprocessResponse,
    UploadUrlRequest,
    UploadUrlResponse,
)
from docflow.services.storage import (
    ALLOWED_MIME_TYPES,
    get_storage,
    sanitize_filename,
    sniff_mime_type,
)
from docflow.worker.tasks import process_document_task

logger = get_logger(__name__)
router = APIRouter(tags=["documents"])


def _enqueue_process_document(
    document_id: uuid.UUID,
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    *,
    force_reprocess: bool = False,
) -> str | None:
    try:
        async_result = process_document_task.delay(
            str(document_id),
            str(tenant_id),
            str(job_id),
            force_reprocess=force_reprocess,
        )
        return str(async_result.id)
    except Exception as exc:
        logger.warning("celery_enqueue_failed", document_id=str(document_id), error=str(exc))
        return None


@router.post(
    "/documents/upload-url", response_model=UploadUrlResponse, status_code=status.HTTP_201_CREATED
)
async def create_upload_url(
    payload: UploadUrlRequest,
    request: Request,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer")),
    db: AsyncSession = Depends(get_tenant_db),
    settings: Settings = Depends(get_settings),
) -> UploadUrlResponse:
    client_ip = request.client.host if request.client else "unknown"
    await get_rate_limiter().check_limit(
        f"upload:{principal.tenant_id}:{client_ip}",
        settings.upload_rate_limit_per_min,
    )

    if payload.mime_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{payload.mime_type}'",
        )
    if payload.file_size_bytes > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds max size of {settings.max_upload_bytes} bytes",
        )

    safe_name = sanitize_filename(payload.filename)
    ext = Path(safe_name).suffix.lower()
    if ext and ext not in ALLOWED_MIME_TYPES[payload.mime_type]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File extension '{ext}' does not match MIME type '{payload.mime_type}'",
        )

    doc_id = uuid.uuid4()
    storage_key = f"tenants/{principal.tenant_id}/documents/{doc_id}/{safe_name}"

    doc = Document(
        id=doc_id,
        tenant_id=principal.tenant_id,
        uploaded_by=principal.user_id,
        filename=safe_name,
        storage_key=storage_key,
        sha256=None,
        mime_type=payload.mime_type,
        file_size_bytes=payload.file_size_bytes,
        status="uploaded",
        doc_type="invoice",
    )
    db.add(doc)
    await db.flush()

    upload_url = get_storage().create_presigned_put_url(
        storage_key,
        payload.mime_type,
        expires_in=settings.presigned_expire_seconds,
    )
    return UploadUrlResponse(
        document_id=doc_id,
        upload_url=upload_url,
        storage_key=storage_key,
        expires_in=settings.presigned_expire_seconds,
    )


@router.post("/documents/{document_id}/complete", response_model=DocumentOut)
async def complete_upload(
    document_id: uuid.UUID,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer")),
    db: AsyncSession = Depends(get_tenant_db),
    settings: Settings = Depends(get_settings),
) -> DocumentOut:
    doc = (
        await db.execute(select(Document).where(Document.id == document_id))
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    if doc.sha256 is not None:
        return DocumentOut.model_validate(doc)

    storage = get_storage()
    try:
        actual_size = storage.head_object(doc.storage_key)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded object not found in storage",
        ) from exc

    if actual_size <= 0 or actual_size > settings.max_upload_bytes:
        storage.delete_object(doc.storage_key)
        await db.delete(doc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file size is invalid or exceeds limit",
        )

    raw_bytes = storage.get_object_bytes(doc.storage_key)
    sniffed = sniff_mime_type(raw_bytes)
    if sniffed is None or sniffed != doc.mime_type:
        storage.delete_object(doc.storage_key)
        await db.delete(doc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content signature does not match declared MIME type",
        )

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    existing_dup = (
        await db.execute(
            select(Document).where(
                Document.tenant_id == principal.tenant_id,
                Document.sha256 == sha256,
                Document.id != doc.id,
            )
        )
    ).scalar_one_or_none()
    if existing_dup is not None:
        storage.delete_object(doc.storage_key)
        await db.delete(doc)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Duplicate document detected for this workspace",
                "duplicate_of": str(existing_dup.id),
                "filename": existing_dup.filename,
            },
        )

    doc.sha256 = sha256
    doc.file_size_bytes = len(raw_bytes)
    doc.status = "processing"

    job = Job(
        tenant_id=principal.tenant_id,
        document_id=doc.id,
        kind="process_document",
        status="queued",
    )
    db.add(job)
    db.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="document.uploaded",
            entity="document",
            entity_id=str(doc.id),
            metadata_json={"filename": doc.filename, "sha256": sha256},
        )
    )
    await db.flush()

    celery_id = _enqueue_process_document(doc.id, principal.tenant_id, job.id)
    if celery_id:
        job.celery_task_id = celery_id

    return DocumentOut.model_validate(doc)


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    status_filter: str | None = Query(default=None, alias="status"),
    doc_type: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> DocumentListResponse:
    stmt = select(Document)
    count_stmt = select(func.count(Document.id))

    if status_filter:
        stmt = stmt.where(Document.status == status_filter)
        count_stmt = count_stmt.where(Document.status == status_filter)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
        count_stmt = count_stmt.where(Document.doc_type == doc_type)
    if q:
        stmt = stmt.where(Document.filename.ilike(f"%{q.strip()}%"))
        count_stmt = count_stmt.where(Document.filename.ilike(f"%{q.strip()}%"))

    total = int((await db.execute(count_stmt)).scalar_one())
    rows = (
        (await db.execute(stmt.order_by(Document.created_at.desc()).limit(limit).offset(offset)))
        .scalars()
        .all()
    )
    return DocumentListResponse(
        items=[DocumentOut.model_validate(r) for r in rows],
        total=total,
    )


@router.get("/documents/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: uuid.UUID,
    _principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> DocumentOut:
    doc = (
        await db.execute(select(Document).where(Document.id == document_id))
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return DocumentOut.model_validate(doc)


@router.get("/documents/{document_id}/file-url", response_model=FileUrlResponse)
async def get_document_file_url(
    document_id: uuid.UUID,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
    settings: Settings = Depends(get_settings),
) -> FileUrlResponse:
    doc = (
        await db.execute(select(Document).where(Document.id == document_id))
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    storage = get_storage()
    url = storage.create_presigned_get_url(
        doc.storage_key,
        expires_in=settings.presigned_expire_seconds,
    )
    page_urls = [
        storage.create_presigned_get_url(
            f"tenants/{principal.tenant_id}/documents/{doc.id}/pages/page_{p}.png",
            expires_in=settings.presigned_expire_seconds,
        )
        for p in range(1, max(1, doc.page_count) + 1)
    ]
    return FileUrlResponse(
        document_id=doc.id,
        url=url,
        mime_type=doc.mime_type,
        page_count=doc.page_count,
        page_image_urls=page_urls,
        expires_in=settings.presigned_expire_seconds,
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    principal: Principal = Depends(require_roles("owner", "admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> Response:
    doc = (
        await db.execute(select(Document).where(Document.id == document_id))
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    get_storage().delete_prefix(f"tenants/{principal.tenant_id}/documents/{doc.id}/")
    db.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="document.deleted",
            entity="document",
            entity_id=str(doc.id),
            metadata_json={"filename": doc.filename},
        )
    )
    await db.delete(doc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/documents/{document_id}/reprocess", response_model=ReprocessResponse)
async def reprocess_document(
    document_id: uuid.UUID,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> ReprocessResponse:
    doc = (
        await db.execute(select(Document).where(Document.id == document_id))
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    doc.status = "processing"
    doc.error = None
    job = Job(
        tenant_id=principal.tenant_id,
        document_id=doc.id,
        kind="reprocess_document",
        status="queued",
    )
    db.add(job)
    await db.flush()
    celery_id = _enqueue_process_document(doc.id, principal.tenant_id, job.id, force_reprocess=True)
    if celery_id:
        job.celery_task_id = celery_id

    return ReprocessResponse(document_id=doc.id, job_id=job.id, status="processing")


@router.get("/documents/{document_id}/events")
async def stream_document_events(
    document_id: uuid.UUID,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
) -> StreamingResponse:
    """Server-Sent Events stream reporting live processing status transitions."""

    async def event_stream() -> AsyncIterator[str]:
        last_status: str | None = None
        for _ in range(30):
            async with tenant_async_session(principal.tenant_id) as session:
                doc = (
                    await session.execute(select(Document).where(Document.id == document_id))
                ).scalar_one_or_none()
                if doc is None:
                    yield f"event: error\ndata: {json.dumps({'detail': 'Document not found'})}\n\n"
                    return
                if doc.status != last_status:
                    last_status = doc.status
                    payload = {
                        "document_id": str(doc.id),
                        "status": doc.status,
                        "doc_type": doc.doc_type,
                        "page_count": doc.page_count,
                        "error": doc.error,
                    }
                    yield f"event: status\ndata: {json.dumps(payload)}\n\n"
                if doc.status in ("approved", "needs_review", "rejected", "failed"):
                    yield f"event: done\ndata: {json.dumps({'status': doc.status})}\n\n"
                    return
            await asyncio.sleep(1.0)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


def _export_rows_to_csv(rows: list[dict[str, Any]]) -> str:
    output = io.StringIO()
    fieldnames = [
        "document_id",
        "filename",
        "status",
        "vendor",
        "invoice_number",
        "date",
        "currency",
        "subtotal",
        "tax",
        "total",
        "model",
        "cost_usd",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow({k: row.get(k, "") for k in fieldnames})
    return output.getvalue()


@router.get("/documents/{document_id}/export")
async def export_document_extraction(
    document_id: uuid.UUID,
    format: str = Query(default="json", pattern="^(json|csv)$"),
    _principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> Response:
    row = (
        await db.execute(
            select(Document, Extraction)
            .join(Extraction, Extraction.document_id == Document.id)
            .where(Document.id == document_id)
            .order_by(Extraction.version.desc())
            .limit(1)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Extraction not found")
    doc, ext = row[0], row[1]
    record = {
        "document_id": str(doc.id),
        "filename": doc.filename,
        "status": ext.status,
        "vendor": ext.fields.get("vendor", ""),
        "invoice_number": ext.fields.get("invoice_number", ""),
        "date": ext.fields.get("date", ""),
        "currency": ext.fields.get("currency", ""),
        "subtotal": ext.fields.get("subtotal", 0),
        "tax": ext.fields.get("tax", 0),
        "total": ext.fields.get("total", 0),
        "line_items": ext.fields.get("line_items", []),
        "model": ext.model,
        "cost_usd": float(ext.cost_usd),
    }
    if format == "csv":
        csv_body = _export_rows_to_csv([record])
        return Response(
            content=csv_body,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{doc.id}.csv"'},
        )
    return Response(content=json.dumps(record, indent=2), media_type="application/json")


@router.get("/exports/extractions")
async def export_all_extractions(
    format: str = Query(default="csv", pattern="^(json|csv)$"),
    status_filter: str | None = Query(default="approved", alias="status"),
    _principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> Response:
    stmt = (
        select(Document, Extraction)
        .join(Extraction, Extraction.document_id == Document.id)
        .order_by(Document.created_at.desc(), Extraction.version.desc())
    )
    if status_filter:
        stmt = stmt.where(Extraction.status == status_filter)
    pairs = (await db.execute(stmt)).all()
    seen_docs: set[uuid.UUID] = set()
    records: list[dict[str, Any]] = []
    for doc, ext in pairs:
        if doc.id in seen_docs:
            continue
        seen_docs.add(doc.id)
        records.append(
            {
                "document_id": str(doc.id),
                "filename": doc.filename,
                "status": ext.status,
                "vendor": ext.fields.get("vendor", ""),
                "invoice_number": ext.fields.get("invoice_number", ""),
                "date": ext.fields.get("date", ""),
                "currency": ext.fields.get("currency", ""),
                "subtotal": ext.fields.get("subtotal", 0),
                "tax": ext.fields.get("tax", 0),
                "total": ext.fields.get("total", 0),
                "line_items": ext.fields.get("line_items", []),
                "model": ext.model,
                "cost_usd": float(ext.cost_usd),
            }
        )
    if format == "csv":
        return Response(
            content=_export_rows_to_csv(records),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="docflow-extractions.csv"'},
        )
    return Response(content=json.dumps(records, indent=2), media_type="application/json")
