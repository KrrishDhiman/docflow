"""Unit tests for webhook HMAC delivery retries/idempotency and RRF hybrid search."""

from __future__ import annotations

import json
import uuid
from unittest.mock import MagicMock

import httpx

from docflow.core.security import verify_webhook_signature
from docflow.db.models import WebhookDelivery, WebhookEndpoint
from docflow.services.search import reciprocal_rank_fusion, rerank_hits
from docflow.services.webhooks import deliver_single_webhook


def test_webhook_retry_then_idempotent_receiver() -> None:
    ep_id = uuid.uuid4()
    tid = uuid.uuid4()
    endpoint = WebhookEndpoint(
        id=ep_id,
        tenant_id=tid,
        url="https://receiver.example/webhook",
        secret="whsec_receiver_secret",
        events=["document.approved"],
        active=True,
    )
    delivery = WebhookDelivery(
        id=uuid.uuid4(),
        tenant_id=tid,
        endpoint_id=ep_id,
        event_id="evt_unique_1",
        event_type="document.approved",
        payload={"event_id": "evt_unique_1", "total": 137.5},
        status="pending",
        attempts=0,
    )

    session = MagicMock()
    session.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=delivery)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=endpoint)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=delivery)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=endpoint)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=delivery)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=endpoint)),
        # 4th call tests idempotency once already delivered
        MagicMock(scalar_one_or_none=MagicMock(return_value=delivery)),
    ]

    seen_events: set[str] = set()
    call_num = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_num
        call_num += 1
        sig = request.headers["X-DocFlow-Signature"]
        ts = int(request.headers["X-DocFlow-Timestamp"])
        evt_id = request.headers["X-DocFlow-Event-Id"]
        assert verify_webhook_signature(endpoint.secret, ts, request.content, sig)
        if call_num <= 2:
            return httpx.Response(500, text="temporary upstream error")
        if evt_id not in seen_events:
            seen_events.add(evt_id)
        return httpx.Response(200, json={"received": True})

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        ok1, retry1 = deliver_single_webhook(session, delivery_id=delivery.id, http_client=client)
        assert ok1 is False and retry1 is True and delivery.status == "retrying"

        ok2, retry2 = deliver_single_webhook(session, delivery_id=delivery.id, http_client=client)
        assert ok2 is False and retry2 is True and delivery.attempts == 2

        ok3, retry3 = deliver_single_webhook(session, delivery_id=delivery.id, http_client=client)
        assert ok3 is True and retry3 is False and delivery.status == "delivered"

        ok4, retry4 = deliver_single_webhook(session, delivery_id=delivery.id, http_client=client)
        assert ok4 is True and retry4 is False
        assert call_num == 3
        assert len(seen_events) == 1
        assert json.loads(json.dumps(delivery.payload))["event_id"] == "evt_unique_1"


def test_rrf_and_reranker() -> None:
    c1 = str(uuid.uuid4())
    c2 = str(uuid.uuid4())
    d1 = str(uuid.uuid4())
    d2 = str(uuid.uuid4())
    vec_rows = [
        {
            "chunk_id": c1,
            "document_id": d1,
            "filename": "a.pdf",
            "page": 1,
            "text": "office chairs",
            "bbox": {},
        },
        {
            "chunk_id": c2,
            "document_id": d2,
            "filename": "b.pdf",
            "page": 1,
            "text": "paint INV-2043",
            "bbox": {},
        },
    ]
    fts_rows = [
        {
            "chunk_id": c2,
            "document_id": d2,
            "filename": "b.pdf",
            "page": 1,
            "text": "paint INV-2043",
            "bbox": {},
        },
    ]
    fused = reciprocal_rank_fusion(vec_rows, fts_rows, limit=5)
    assert fused[0].chunk_id == uuid.UUID(c2)
    reranked = rerank_hits("INV-2043", fused, limit=5)
    assert reranked[0].chunk_id == uuid.UUID(c2)
