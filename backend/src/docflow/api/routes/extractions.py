"""Human-in-the-loop extraction review endpoints (get, patch, approve, reject)."""

import json
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from docflow.api.deps import Principal, get_tenant_db, require_roles
from docflow.db.models import AuditLog, Document, Extraction, FieldCorrection, LineItem
from docflow.schemas.extraction import ExtractionFieldsSchema, ExtractionPayloadSchema
from docflow.schemas.extractions import (
    ApproveRequest,
    ExtractionOut,
    ExtractionPatchRequest,
    FieldCorrectionOut,
    LineItemOut,
    RejectRequest,
)
from docflow.services.extractor import validate_extraction
from docflow.services.webhooks import create_deliveries_async
from docflow.worker.tasks import deliver_webhook_task

router = APIRouter(tags=["extractions"])


async def _load_extraction_response(db: AsyncSession, extraction: Extraction) -> ExtractionOut:
    corrections = (
        (
            await db.execute(
                select(FieldCorrection)
                .where(FieldCorrection.extraction_id == extraction.id)
                .order_by(FieldCorrection.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    items = (
        (
            await db.execute(
                select(LineItem)
                .where(LineItem.extraction_id == extraction.id)
                .order_by(LineItem.line_index.asc())
            )
        )
        .scalars()
        .all()
    )
    return ExtractionOut(
        id=extraction.id,
        tenant_id=extraction.tenant_id,
        document_id=extraction.document_id,
        version=extraction.version,
        status=extraction.status,
        fields=extraction.fields,
        confidences=extraction.confidences,
        field_bboxes=extraction.field_bboxes,
        validation_errors=extraction.validation_errors,
        model=extraction.model,
        prompt_version=extraction.prompt_version,
        tokens_in=extraction.tokens_in,
        tokens_out=extraction.tokens_out,
        cost_usd=float(extraction.cost_usd),
        latency_ms=extraction.latency_ms,
        repair_attempts=extraction.repair_attempts,
        created_at=extraction.created_at,
        updated_at=extraction.updated_at,
        line_items=[
            LineItemOut(
                id=li.id,
                line_index=li.line_index,
                description=li.description,
                quantity=float(li.quantity),
                unit_price=float(li.unit_price),
                amount=float(li.amount),
            )
            for li in items
        ],
        corrections=[FieldCorrectionOut.model_validate(c) for c in corrections],
    )


async def _apply_patch(
    db: AsyncSession,
    *,
    extraction: Extraction,
    patch: ExtractionPatchRequest,
    principal: Principal,
) -> None:
    updated = dict(extraction.fields)
    scalar_keys = ("vendor", "invoice_number", "date", "currency", "subtotal", "tax", "total")

    for key in scalar_keys:
        new_val = getattr(patch, key)
        if new_val is not None:
            old_val = updated.get(key)
            if str(old_val) != str(new_val):
                db.add(
                    FieldCorrection(
                        tenant_id=principal.tenant_id,
                        extraction_id=extraction.id,
                        field_name=key,
                        original_value=None if old_val is None else str(old_val),
                        corrected_value=str(new_val),
                        reviewer_id=principal.user_id,
                    )
                )
                updated[key] = new_val
                confs = dict(extraction.confidences)
                confs[key] = 1.0
                extraction.confidences = confs

    if patch.line_items is not None:
        old_items = updated.get("line_items", [])
        new_items_raw = [item.model_dump() for item in patch.line_items]
        if json.dumps(old_items, sort_keys=True) != json.dumps(new_items_raw, sort_keys=True):
            db.add(
                FieldCorrection(
                    tenant_id=principal.tenant_id,
                    extraction_id=extraction.id,
                    field_name="line_items",
                    original_value=json.dumps(old_items),
                    corrected_value=json.dumps(new_items_raw),
                    reviewer_id=principal.user_id,
                )
            )
            updated["line_items"] = new_items_raw
            old_rows = (
                (await db.execute(select(LineItem).where(LineItem.extraction_id == extraction.id)))
                .scalars()
                .all()
            )
            for row in old_rows:
                await db.delete(row)
            await db.flush()
            for idx, li in enumerate(patch.line_items):
                db.add(
                    LineItem(
                        tenant_id=principal.tenant_id,
                        extraction_id=extraction.id,
                        line_index=idx,
                        description=li.description,
                        quantity=Decimal(str(li.quantity)),
                        unit_price=Decimal(str(li.unit_price)),
                        amount=Decimal(str(li.amount)),
                    )
                )

    extraction.fields = updated
    payload = ExtractionPayloadSchema(
        fields=ExtractionFieldsSchema.model_validate(updated),
        confidences=extraction.confidences,
    )
    extraction.validation_errors = validate_extraction(payload)


@router.get("/documents/{document_id}/extraction", response_model=ExtractionOut)
async def get_document_extraction(
    document_id: uuid.UUID,
    _principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> ExtractionOut:
    ext = (
        await db.execute(
            select(Extraction)
            .where(Extraction.document_id == document_id)
            .order_by(Extraction.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if ext is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Extraction not found")
    return await _load_extraction_response(db, ext)


@router.patch("/extractions/{extraction_id}", response_model=ExtractionOut)
async def patch_extraction(
    extraction_id: uuid.UUID,
    payload: ExtractionPatchRequest,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> ExtractionOut:
    ext = (
        await db.execute(
            select(Extraction)
            .options(selectinload(Extraction.line_items))
            .where(Extraction.id == extraction_id)
        )
    ).scalar_one_or_none()
    if ext is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Extraction not found")

    await _apply_patch(db, extraction=ext, patch=payload, principal=principal)
    db.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="extraction.edited",
            entity="extraction",
            entity_id=str(ext.id),
            metadata_json={"document_id": str(ext.document_id)},
        )
    )
    await db.flush()
    return await _load_extraction_response(db, ext)


@router.post("/extractions/{extraction_id}/approve", response_model=ExtractionOut)
async def approve_extraction(
    extraction_id: uuid.UUID,
    body: ApproveRequest | None = None,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> ExtractionOut:
    ext = (
        await db.execute(select(Extraction).where(Extraction.id == extraction_id))
    ).scalar_one_or_none()
    if ext is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Extraction not found")

    if body and body.edits is not None:
        await _apply_patch(db, extraction=ext, patch=body.edits, principal=principal)

    ext.status = "approved"
    doc = (await db.execute(select(Document).where(Document.id == ext.document_id))).scalar_one()
    doc.status = "approved"

    db.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="extraction.approved",
            entity="extraction",
            entity_id=str(ext.id),
            metadata_json={"document_id": str(doc.id)},
        )
    )

    delivery_ids = await create_deliveries_async(
        db,
        tenant_id=principal.tenant_id,
        event_type="document.approved",
        event_id=f"doc:{doc.id}:v{ext.version}:approved",
        payload={
            "document_id": str(doc.id),
            "extraction_id": str(ext.id),
            "status": "approved",
            "fields": ext.fields,
        },
    )
    await db.flush()

    for did in delivery_ids:
        try:
            deliver_webhook_task.delay(str(did), str(principal.tenant_id))
        except Exception:
            pass

    return await _load_extraction_response(db, ext)


@router.post("/extractions/{extraction_id}/reject", response_model=ExtractionOut)
async def reject_extraction(
    extraction_id: uuid.UUID,
    body: RejectRequest | None = None,
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> ExtractionOut:
    ext = (
        await db.execute(select(Extraction).where(Extraction.id == extraction_id))
    ).scalar_one_or_none()
    if ext is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Extraction not found")

    reason = body.reason if body else None
    ext.status = "rejected"
    doc = (await db.execute(select(Document).where(Document.id == ext.document_id))).scalar_one()
    doc.status = "rejected"
    if reason:
        doc.error = reason

    db.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="extraction.rejected",
            entity="extraction",
            entity_id=str(ext.id),
            metadata_json={"document_id": str(doc.id), "reason": reason},
        )
    )

    delivery_ids = await create_deliveries_async(
        db,
        tenant_id=principal.tenant_id,
        event_type="document.rejected",
        event_id=f"doc:{doc.id}:v{ext.version}:rejected",
        payload={
            "document_id": str(doc.id),
            "extraction_id": str(ext.id),
            "status": "rejected",
            "reason": reason,
        },
    )
    await db.flush()

    for did in delivery_ids:
        try:
            deliver_webhook_task.delay(str(did), str(principal.tenant_id))
        except Exception:
            pass

    return await _load_extraction_response(db, ext)
