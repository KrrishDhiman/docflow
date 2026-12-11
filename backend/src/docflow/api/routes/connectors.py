"""Phase 12 ingestion connectors: Google Drive import and email-in webhook."""

from __future__ import annotations

import base64
import hashlib
import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from docflow.api.deps import Principal, get_tenant_db, require_roles
from docflow.api.routes.documents import _enqueue_process_document
from docflow.core.config import Settings, get_settings
from docflow.db.models import AuditLog, Document, Job
from docflow.schemas.documents import DocumentOut
from docflow.services.storage import (
    ALLOWED_MIME_TYPES,
    get_storage,
    sanitize_filename,
    sniff_mime_type,
)

router = APIRouter(tags=["connectors"])


class GDriveImportRequest(BaseModel):
    file_id: str = Field(min_length=3, max_length=256)
    access_token: str = Field(min_length=5)
    filename: str = Field(default="drive-invoice.pdf", max_length=512)


class EmailIngestRequest(BaseModel):
    sender: str = Field(min_length=3, max_length=320)
    subject: str = Field(default="", max_length=500)
    filename: str = Field(min_length=1, max_length=512)
    content_base64: str = Field(min_length=8)


async def _ingest_raw_bytes(
    *,
    db: AsyncSession,
    principal: Principal,
    filename: str,
    raw_bytes: bytes,
    source: str,
    metadata: dict[str, str],
    settings: Settings,
) -> DocumentOut:
    if len(raw_bytes) <= 0 or len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Attachment size is empty or exceeds max upload limit",
        )
    sniffed = sniff_mime_type(raw_bytes)
    if sniffed is None or sniffed not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported or unrecognized file bytes",
        )

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    existing = (
        await db.execute(
            select(Document).where(
                Document.tenant_id == principal.tenant_id,
                Document.sha256 == sha256,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Duplicate document detected",
                "duplicate_of": str(existing.id),
            },
        )

    doc_id = uuid.uuid4()
    safe_name = sanitize_filename(filename)
    storage_key = f"tenants/{principal.tenant_id}/documents/{doc_id}/{safe_name}"
    get_storage().put_object_bytes(storage_key, raw_bytes, sniffed)

    doc = Document(
        id=doc_id,
        tenant_id=principal.tenant_id,
        uploaded_by=principal.user_id,
        filename=safe_name,
        storage_key=storage_key,
        sha256=sha256,
        mime_type=sniffed,
        file_size_bytes=len(raw_bytes),
        status="processing",
        doc_type="invoice",
    )
    db.add(doc)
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
            action=f"document.ingested.{source}",
            entity="document",
            entity_id=str(doc.id),
            metadata_json=metadata,
        )
    )
    await db.flush()
    celery_id = _enqueue_process_document(doc.id, principal.tenant_id, job.id)
    if celery_id:
        job.celery_task_id = celery_id
    return DocumentOut.model_validate(doc)


@router.post(
    "/connectors/gdrive/import", response_model=DocumentOut, status_code=status.HTTP_201_CREATED
)
async def import_from_google_drive(
    payload: GDriveImportRequest,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer")),
    db: AsyncSession = Depends(get_tenant_db),
    settings: Settings = Depends(get_settings),
) -> DocumentOut:
    url = f"https://www.googleapis.com/drive/v3/files/{payload.file_id}?alt=media"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(url, headers={"Authorization": f"Bearer {payload.access_token}"})
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to download file from Google Drive (HTTP {resp.status_code})",
        )
    return await _ingest_raw_bytes(
        db=db,
        principal=principal,
        filename=payload.filename,
        raw_bytes=resp.content,
        source="gdrive",
        metadata={"file_id": payload.file_id},
        settings=settings,
    )


@router.post("/ingest/email", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def ingest_email_attachment(
    payload: EmailIngestRequest,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer")),
    db: AsyncSession = Depends(get_tenant_db),
    settings: Settings = Depends(get_settings),
) -> DocumentOut:
    try:
        raw_bytes = base64.b64decode(payload.content_base64, validate=True)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid base64 attachment content",
        ) from exc

    return await _ingest_raw_bytes(
        db=db,
        principal=principal,
        filename=payload.filename,
        raw_bytes=raw_bytes,
        source="email",
        metadata={"sender": payload.sender, "subject": payload.subject},
        settings=settings,
    )
