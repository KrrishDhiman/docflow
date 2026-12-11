"""CRUD routes for outgoing webhooks, test triggers, delivery logs, and tenant API keys."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, HttpUrl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from docflow.api.deps import Principal, get_tenant_db, require_roles
from docflow.core.security import generate_api_key
from docflow.db.models import ApiKey, AuditLog, WebhookDelivery, WebhookEndpoint
from docflow.worker.tasks import deliver_webhook_task

router = APIRouter(tags=["webhooks-and-keys"])


class WebhookCreateRequest(BaseModel):
    url: HttpUrl
    secret: str | None = Field(default=None, min_length=8, max_length=255)
    events: list[str] = Field(
        default_factory=lambda: [
            "document.approved",
            "document.needs_review",
            "document.rejected",
            "document.failed",
        ]
    )
    active: bool = True


class WebhookPatchRequest(BaseModel):
    url: HttpUrl | None = None
    events: list[str] | None = None
    active: bool | None = None


class WebhookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    url: str
    events: list[str]
    active: bool
    created_at: datetime
    secret: str | None = None


class WebhookDeliveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    endpoint_id: uuid.UUID
    event_id: str
    event_type: str
    status: str
    attempts: int
    response_code: int | None
    last_error: str | None
    next_retry_at: datetime | None
    created_at: datetime


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    role: str = Field(default="admin", pattern="^(admin|reviewer|viewer)$")


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    prefix: str
    role: str
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class ApiKeyCreatedResponse(ApiKeyOut):
    raw_key: str


@router.post("/webhooks", response_model=WebhookOut, status_code=status.HTTP_201_CREATED)
async def create_webhook(
    payload: WebhookCreateRequest,
    principal: Principal = Depends(require_roles("owner", "admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> WebhookOut:
    secret_val = payload.secret or f"whsec_{secrets.token_urlsafe(24)}"
    ep = WebhookEndpoint(
        tenant_id=principal.tenant_id,
        url=str(payload.url),
        secret=secret_val,
        events=payload.events,
        active=payload.active,
    )
    db.add(ep)
    db.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="webhook.created",
            entity="webhook_endpoint",
            entity_id=str(ep.id),
            metadata_json={"url": str(payload.url)},
        )
    )
    await db.flush()
    return WebhookOut(
        id=ep.id,
        url=ep.url,
        events=ep.events,
        active=ep.active,
        created_at=ep.created_at,
        secret=ep.secret,
    )


@router.get("/webhooks", response_model=list[WebhookOut])
async def list_webhooks(
    _principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> list[WebhookOut]:
    rows = (
        (await db.execute(select(WebhookEndpoint).order_by(WebhookEndpoint.created_at.desc())))
        .scalars()
        .all()
    )
    return [
        WebhookOut(
            id=r.id,
            url=r.url,
            events=r.events,
            active=r.active,
            created_at=r.created_at,
            secret=None,
        )
        for r in rows
    ]


@router.patch("/webhooks/{webhook_id}", response_model=WebhookOut)
async def update_webhook(
    webhook_id: uuid.UUID,
    payload: WebhookPatchRequest,
    _principal: Principal = Depends(require_roles("owner", "admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> WebhookOut:
    ep = (
        await db.execute(select(WebhookEndpoint).where(WebhookEndpoint.id == webhook_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook not found")
    if payload.url is not None:
        ep.url = str(payload.url)
    if payload.events is not None:
        ep.events = payload.events
    if payload.active is not None:
        ep.active = payload.active
    await db.flush()
    return WebhookOut(
        id=ep.id,
        url=ep.url,
        events=ep.events,
        active=ep.active,
        created_at=ep.created_at,
        secret=None,
    )


@router.delete("/webhooks/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_webhook(
    webhook_id: uuid.UUID,
    _principal: Principal = Depends(require_roles("owner", "admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> Response:
    ep = (
        await db.execute(select(WebhookEndpoint).where(WebhookEndpoint.id == webhook_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook not found")
    await db.delete(ep)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/webhooks/{webhook_id}/test")
async def test_webhook(
    webhook_id: uuid.UUID,
    principal: Principal = Depends(require_roles("owner", "admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> dict[str, Any]:
    ep = (
        await db.execute(select(WebhookEndpoint).where(WebhookEndpoint.id == webhook_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook not found")

    event_id = f"test_{uuid.uuid4().hex}"
    delivery = WebhookDelivery(
        tenant_id=principal.tenant_id,
        endpoint_id=ep.id,
        event_id=event_id,
        event_type="webhook.test",
        payload={
            "event_id": event_id,
            "event_type": "webhook.test",
            "tenant_id": str(principal.tenant_id),
            "data": {"message": "DocFlow webhook connectivity check"},
        },
        status="pending",
        attempts=0,
    )
    db.add(delivery)
    await db.flush()

    try:
        deliver_webhook_task.delay(str(delivery.id), str(principal.tenant_id))
    except Exception:
        pass
    return {"delivery_id": str(delivery.id), "event_id": event_id, "status": "queued"}


@router.get("/webhooks/{webhook_id}/deliveries", response_model=list[WebhookDeliveryOut])
async def list_webhook_deliveries(
    webhook_id: uuid.UUID,
    _principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> list[WebhookDeliveryOut]:
    ep = (
        await db.execute(select(WebhookEndpoint).where(WebhookEndpoint.id == webhook_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook not found")

    rows = (
        (
            await db.execute(
                select(WebhookDelivery)
                .where(WebhookDelivery.endpoint_id == webhook_id)
                .order_by(WebhookDelivery.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    return [WebhookDeliveryOut.model_validate(r) for r in rows]


@router.post("/api-keys", response_model=ApiKeyCreatedResponse, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    payload: ApiKeyCreateRequest,
    principal: Principal = Depends(require_roles("owner", "admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> ApiKeyCreatedResponse:
    raw_key, prefix, key_hash = generate_api_key()
    key_row = ApiKey(
        tenant_id=principal.tenant_id,
        name=payload.name,
        prefix=prefix,
        key_hash=key_hash,
        role=payload.role,
    )
    db.add(key_row)
    db.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="api_key.created",
            entity="api_key",
            entity_id=str(key_row.id),
            metadata_json={"name": payload.name, "prefix": prefix},
        )
    )
    await db.flush()
    return ApiKeyCreatedResponse(
        id=key_row.id,
        name=key_row.name,
        prefix=key_row.prefix,
        role=key_row.role,
        last_used_at=key_row.last_used_at,
        revoked_at=key_row.revoked_at,
        created_at=key_row.created_at,
        raw_key=raw_key,
    )


@router.get("/api-keys", response_model=list[ApiKeyOut])
async def list_api_keys(
    _principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> list[ApiKeyOut]:
    rows = (await db.execute(select(ApiKey).order_by(ApiKey.created_at.desc()))).scalars().all()
    return [ApiKeyOut.model_validate(r) for r in rows]


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_key(
    key_id: uuid.UUID,
    principal: Principal = Depends(require_roles("owner", "admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> Response:
    row = (await db.execute(select(ApiKey).where(ApiKey.id == key_id))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    row.revoked_at = datetime.now(UTC)
    db.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_id=principal.user_id,
            action="api_key.revoked",
            entity="api_key",
            entity_id=str(row.id),
            metadata_json={"prefix": row.prefix},
        )
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
