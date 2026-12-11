"""HMAC-signed webhook enqueueing and idempotent retry delivery service."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from docflow.core.security import sign_webhook_payload
from docflow.db.models import WebhookDelivery, WebhookEndpoint

MAX_WEBHOOK_ATTEMPTS = 5


def create_deliveries_sync(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    event_type: str,
    payload: dict[str, Any],
    event_id: str | None = None,
) -> list[uuid.UUID]:
    """Create WebhookDelivery records for matching active endpoints (idempotent per event_id)."""
    eid = event_id or f"evt_{uuid.uuid4().hex}"
    endpoints = (
        session.execute(
            select(WebhookEndpoint).where(
                WebhookEndpoint.tenant_id == tenant_id,
                WebhookEndpoint.active.is_(True),
            )
        )
        .scalars()
        .all()
    )
    delivery_ids: list[uuid.UUID] = []
    for ep in endpoints:
        if ep.events and event_type not in ep.events:
            continue
        existing = session.execute(
            select(WebhookDelivery).where(
                WebhookDelivery.endpoint_id == ep.id,
                WebhookDelivery.event_id == eid,
            )
        ).scalar_one_or_none()
        if existing is not None:
            continue
        delivery = WebhookDelivery(
            tenant_id=tenant_id,
            endpoint_id=ep.id,
            event_id=eid,
            event_type=event_type,
            payload={
                "event_id": eid,
                "event_type": event_type,
                "tenant_id": str(tenant_id),
                "data": payload,
            },
            status="pending",
            attempts=0,
        )
        session.add(delivery)
        session.flush()
        delivery_ids.append(delivery.id)
    return delivery_ids


async def create_deliveries_async(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    event_type: str,
    payload: dict[str, Any],
    event_id: str | None = None,
) -> list[uuid.UUID]:
    """Async variant of create_deliveries_sync for API-triggered approvals/tests."""
    eid = event_id or f"evt_{uuid.uuid4().hex}"
    endpoints = (
        (
            await session.execute(
                select(WebhookEndpoint).where(
                    WebhookEndpoint.tenant_id == tenant_id,
                    WebhookEndpoint.active.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    delivery_ids: list[uuid.UUID] = []
    for ep in endpoints:
        if ep.events and event_type not in ep.events:
            continue
        existing = (
            await session.execute(
                select(WebhookDelivery).where(
                    WebhookDelivery.endpoint_id == ep.id,
                    WebhookDelivery.event_id == eid,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            continue
        delivery = WebhookDelivery(
            tenant_id=tenant_id,
            endpoint_id=ep.id,
            event_id=eid,
            event_type=event_type,
            payload={
                "event_id": eid,
                "event_type": event_type,
                "tenant_id": str(tenant_id),
                "data": payload,
            },
            status="pending",
            attempts=0,
        )
        session.add(delivery)
        await session.flush()
        delivery_ids.append(delivery.id)
    return delivery_ids


def deliver_single_webhook(
    session: Session,
    *,
    delivery_id: uuid.UUID,
    http_client: httpx.Client | None = None,
) -> tuple[bool, bool]:
    """Attempt webhook HTTP POST. Returns (delivered, should_retry)."""
    delivery = session.execute(
        select(WebhookDelivery).where(WebhookDelivery.id == delivery_id)
    ).scalar_one_or_none()
    if delivery is None:
        return False, False
    if delivery.status == "delivered":
        return True, False

    endpoint = session.execute(
        select(WebhookEndpoint).where(WebhookEndpoint.id == delivery.endpoint_id)
    ).scalar_one_or_none()
    if endpoint is None or not endpoint.active:
        delivery.status = "failed"
        delivery.last_error = "Endpoint inactive or missing"
        return False, False

    ts = int(datetime.now(UTC).timestamp())
    body_bytes = json.dumps(delivery.payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    signature = sign_webhook_payload(endpoint.secret, ts, body_bytes)
    headers = {
        "Content-Type": "application/json",
        "X-DocFlow-Event-Id": delivery.event_id,
        "X-DocFlow-Event-Type": delivery.event_type,
        "X-DocFlow-Timestamp": str(ts),
        "X-DocFlow-Signature": signature,
    }

    delivery.attempts += 1
    try:
        if http_client is not None:
            resp = http_client.post(endpoint.url, content=body_bytes, headers=headers, timeout=10.0)
        else:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(endpoint.url, content=body_bytes, headers=headers)
        delivery.response_code = resp.status_code
        if 200 <= resp.status_code < 300:
            delivery.status = "delivered"
            delivery.last_error = None
            delivery.next_retry_at = None
            return True, False
        delivery.last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
    except Exception as exc:
        delivery.last_error = str(exc)[:300]

    if delivery.attempts >= MAX_WEBHOOK_ATTEMPTS:
        delivery.status = "failed"
        delivery.next_retry_at = None
        return False, False

    delay_sec = 2**delivery.attempts
    delivery.status = "retrying"
    delivery.next_retry_at = datetime.now(UTC) + timedelta(seconds=delay_sec)
    return False, True
