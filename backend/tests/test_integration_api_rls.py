"""Full Postgres + RLS + LangGraph PostgresSaver + API integration tests.

Runs automatically when Postgres is available (or when RUN_PG_TESTS=1).
"""

from __future__ import annotations

import io
import os
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from sqlalchemy import create_engine, text

from docflow.core.config import get_settings
from docflow.db.init_checkpoints import setup_checkpoints
from docflow.db.session import reset_engines
from docflow.main import create_app
from docflow.pipeline.graph import SimulatedWorkerCrash, run_document_pipeline
from docflow.schemas.extraction import ClassificationSchema, ExtractionPayloadSchema, LLMCallMeta
from docflow.services.llm import DemoLLMProvider, set_llm_override
from docflow.services.storage import set_storage_override


class InMemoryStorage:
    """Thread-safe in-memory S3 stub simulating presigned PUT/GET URLs."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def create_presigned_put_url(
        self, key: str, content_type: str, expires_in: int | None = None
    ) -> str:
        return f"https://storage.local/put/{key}"

    def create_presigned_get_url(self, key: str, expires_in: int | None = None) -> str:
        return f"https://storage.local/get/{key}"

    def head_object(self, key: str) -> int:
        if key not in self.objects:
            raise FileNotFoundError(key)
        return len(self.objects[key])

    def get_object_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def put_object_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = data

    def delete_object(self, key: str) -> None:
        self.objects.pop(key, None)

    def delete_prefix(self, prefix: str) -> None:
        for k in [key for key in self.objects if key.startswith(prefix)]:
            self.objects.pop(k, None)


def _make_invoice_pdf(vendor: str, inv_no: str, date_str: str, item: str, amt: float) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.drawString(72, 720, f"Vendor: {vendor}")
    c.drawString(72, 700, f"Invoice Number: {inv_no}")
    c.drawString(72, 680, f"Invoice Date: {date_str}")
    c.drawString(72, 660, "Currency: USD")
    c.drawString(72, 620, f"{item} 1 ${amt:.2f} ${amt:.2f}")
    c.drawString(72, 580, f"Subtotal: ${amt:.2f}")
    c.drawString(72, 560, "Tax: $0.00")
    c.drawString(72, 540, f"Total: ${amt:.2f}")
    c.save()
    return buf.getvalue()


def _pg_reachable() -> bool:
    url = os.getenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+psycopg://docflow:docflow_dev_password@localhost:5432/docflow",
    ).replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        with psycopg.connect(url, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_PG_TESTS") != "1" and not _pg_reachable(),
    reason="Postgres integration tests require running pgvector Postgres instance",
)


@pytest.fixture(scope="module", autouse=True)
def _migrated_database() -> Iterator[None]:
    from alembic import command
    from alembic.config import Config

    mig_url = os.getenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+psycopg://docflow:docflow_dev_password@localhost:5432/docflow",
    )
    os.environ["MIGRATION_DATABASE_URL"] = mig_url
    get_settings.cache_clear()
    reset_engines()

    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")
    setup_checkpoints(
        db_url=mig_url,
        app_user=os.getenv("DOCFLOW_APP_USER", "docflow_app"),
    )

    # Clean slate for test module
    engine = create_engine(mig_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE audit_log, api_keys, webhook_deliveries, webhook_endpoints, "
                "jobs, chunks, field_corrections, line_items, extractions, documents, "
                "memberships, users, tenants CASCADE"
            )
        )
    yield
    engine.dispose()


@pytest.fixture()
def memory_storage() -> Iterator[InMemoryStorage]:
    store = InMemoryStorage()
    set_storage_override(store)
    yield store
    set_storage_override(None)


@pytest.mark.asyncio
async def test_rls_isolation_every_endpoint_and_end_to_end(
    memory_storage: InMemoryStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app()
    transport = ASGITransport(app=app)
    # Prevent Celery task dispatch from trying to contact unreachable worker during inline test
    monkeypatch.setattr(
        "docflow.api.routes.documents._enqueue_process_document",
        lambda *_args, **_kwargs: "mock-celery-task-id",
    )

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Register Tenant A and Tenant B
        reg_a = await client.post(
            "/auth/register",
            json={
                "email": f"alpha-{uuid.uuid4().hex[:6]}@example.com",
                "password": "Password123!",
                "tenant_name": "Alpha Corp",
            },
        )
        assert reg_a.status_code == 201, reg_a.text
        tok_a = reg_a.json()["access_token"]
        tid_a = uuid.UUID(reg_a.json()["tenant_id"])

        reg_b = await client.post(
            "/auth/register",
            json={
                "email": f"beta-{uuid.uuid4().hex[:6]}@example.com",
                "password": "Password123!",
                "tenant_name": "Beta Corp",
            },
        )
        assert reg_b.status_code == 201, reg_b.text
        tok_b = reg_b.json()["access_token"]

        headers_a = {"Authorization": f"Bearer {tok_a}"}
        headers_b = {"Authorization": f"Bearer {tok_b}"}

        # 2. Tenant A uploads an invoice PDF via presigned URL + complete
        pdf_a = _make_invoice_pdf(
            "Acme Paint Co", "INV-2043", "2026-03-15", "Exterior Paint", 250.00
        )
        up_resp = await client.post(
            "/documents/upload-url",
            headers=headers_a,
            json={
                "filename": "acme_march.pdf",
                "mime_type": "application/pdf",
                "file_size_bytes": len(pdf_a),
            },
        )
        assert up_resp.status_code == 201
        doc_id = up_resp.json()["document_id"]
        storage_key = up_resp.json()["storage_key"]
        memory_storage.put_object_bytes(storage_key, pdf_a, "application/pdf")

        comp_resp = await client.post(f"/documents/{doc_id}/complete", headers=headers_a)
        assert comp_resp.status_code == 200
        assert comp_resp.json()["status"] == "processing"

        # 3. Duplicate upload check (SHA-256)
        dup_up = await client.post(
            "/documents/upload-url",
            headers=headers_a,
            json={
                "filename": "acme_march_copy.pdf",
                "mime_type": "application/pdf",
                "file_size_bytes": len(pdf_a),
            },
        )
        assert dup_up.status_code == 201
        memory_storage.put_object_bytes(dup_up.json()["storage_key"], pdf_a, "application/pdf")
        dup_comp = await client.post(
            f"/documents/{dup_up.json()['document_id']}/complete",
            headers=headers_a,
        )
        assert dup_comp.status_code == 409
        assert dup_comp.json()["detail"]["duplicate_of"] == doc_id

        # 4. Run LangGraph pipeline with crash injection -> resume -> zero repeated LLM calls!
        class CountingLLM(DemoLLMProvider):
            def __init__(self) -> None:
                super().__init__()
                self.classify_calls = 0
                self.extract_calls = 0

            def classify(self, text: str) -> tuple[ClassificationSchema, LLMCallMeta]:
                self.classify_calls += 1
                return super().classify(text)

            def extract(
                self, text: str, tables: list[list[list[str]]] | None = None
            ) -> tuple[ExtractionPayloadSchema, LLMCallMeta]:
                self.extract_calls += 1
                return super().extract(text, tables=tables)

        counting_llm = CountingLLM()
        set_llm_override(counting_llm)
        try:
            monkeypatch.setenv("DOCFLOW_FAIL_AT_NODE", "validate")
            with pytest.raises(SimulatedWorkerCrash):
                run_document_pipeline(
                    document_id=uuid.UUID(doc_id),
                    tenant_id=tid_a,
                    storage_key=storage_key,
                    mime_type="application/pdf",
                    sha256=comp_resp.json()["sha256"],
                    llm=counting_llm,
                    storage=memory_storage,
                    use_postgres_checkpointer=True,
                )
            assert counting_llm.classify_calls == 1
            assert counting_llm.extract_calls == 1

            # Clear crash trigger and resume from PostgresSaver checkpoint
            monkeypatch.delenv("DOCFLOW_FAIL_AT_NODE", raising=False)
            resumed_state = run_document_pipeline(
                document_id=uuid.UUID(doc_id),
                tenant_id=tid_a,
                storage_key=storage_key,
                mime_type="application/pdf",
                sha256=comp_resp.json()["sha256"],
                llm=counting_llm,
                storage=memory_storage,
                use_postgres_checkpointer=True,
            )
            assert resumed_state["final_status"] == "approved"
            assert counting_llm.classify_calls == 1
            assert counting_llm.extract_calls == 1
        finally:
            set_llm_override(None)

        # 5. Tenant A creates webhook & API key & edits/approves extraction
        ext_resp = await client.get(f"/documents/{doc_id}/extraction", headers=headers_a)
        assert ext_resp.status_code == 200
        ext_id = ext_resp.json()["id"]

        patch_resp = await client.patch(
            f"/extractions/{ext_id}",
            headers=headers_a,
            json={"vendor": "Acme Industrial Paint Co"},
        )
        assert patch_resp.status_code == 200
        assert len(patch_resp.json()["corrections"]) == 1

        wh_resp = await client.post(
            "/webhooks",
            headers=headers_a,
            json={"url": "https://example.com/hook", "events": ["document.approved"]},
        )
        assert wh_resp.status_code == 201
        wh_id = wh_resp.json()["id"]

        key_resp = await client.post(
            "/api-keys",
            headers=headers_a,
            json={"name": "ERP Sync", "role": "admin"},
        )
        assert key_resp.status_code == 201
        key_id = key_resp.json()["id"]
        raw_api_key = key_resp.json()["raw_key"]

        # Verify API key auth works for Tenant A
        me_key = await client.get("/me", headers={"X-API-Key": raw_api_key})
        assert me_key.status_code == 200
        assert me_key.json()["tenant_id"] == str(tid_a)

        # 6. Verify Hybrid Search, SQL Ask, Export, and Analytics for Tenant A
        search_resp = await client.get("/search?q=INV-2043", headers=headers_a)
        assert search_resp.status_code == 200
        assert len(search_resp.json()["hits"]) >= 1

        ask_sql = await client.post(
            "/ask",
            headers=headers_a,
            json={"question": "How much did we pay Acme in March?", "stream": False},
        )
        assert ask_sql.status_code == 200
        assert ask_sql.json()["route"] == "sql"
        assert ask_sql.json()["sql_rows"][0]["total_spend"] == 250.0

        ask_rag = await client.post(
            "/ask",
            headers=headers_a,
            json={"question": "Which invoice mentions Exterior Paint?", "stream": False},
        )
        assert ask_rag.status_code == 200
        assert ask_rag.json()["route"] == "vector_search"
        assert ask_rag.json()["citations"][0]["page"] == 1

        spend_resp = await client.get("/analytics/spend-by-vendor", headers=headers_a)
        assert spend_resp.status_code == 200
        assert spend_resp.json()[0]["total_spend"] == 250.0

        # 7. CROSS-TENANT ISOLATION CHECK ON EVERY ENDPOINT (Tenant B gets 404 or empty!)
        for method, path, body in (
            ("GET", f"/documents/{doc_id}", None),
            ("GET", f"/documents/{doc_id}/file-url", None),
            ("POST", f"/documents/{doc_id}/reprocess", None),
            ("DELETE", f"/documents/{doc_id}", None),
            ("GET", f"/documents/{doc_id}/export", None),
            ("GET", f"/documents/{doc_id}/extraction", None),
            ("PATCH", f"/extractions/{ext_id}", {"vendor": "Hijacked"}),
            ("POST", f"/extractions/{ext_id}/approve", None),
            ("POST", f"/extractions/{ext_id}/reject", None),
            ("PATCH", f"/webhooks/{wh_id}", {"active": False}),
            ("DELETE", f"/webhooks/{wh_id}", None),
            ("POST", f"/webhooks/{wh_id}/test", None),
            ("GET", f"/webhooks/{wh_id}/deliveries", None),
            ("DELETE", f"/api-keys/{key_id}", None),
        ):
            r = await client.request(method, path, headers=headers_b, json=body)
            assert r.status_code == 404, f"Expected 404 on {method} {path}, got {r.status_code}"

        assert (await client.get("/documents", headers=headers_b)).json()["items"] == []
        assert (await client.get("/search?q=INV-2043", headers=headers_b)).json()["hits"] == []
        assert (await client.get("/webhooks", headers=headers_b)).json() == []
        assert (await client.get("/api-keys", headers=headers_b)).json() == []
        assert (await client.get("/analytics/spend-by-vendor", headers=headers_b)).json() == []

    # 8. Direct Postgres RLS check as restricted docflow_app role
    app_url = get_settings().sync_database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(app_url) as conn:
        with conn.cursor() as cur:
            # No app.tenant_id set -> must fail closed and return 0 rows!
            cur.execute("SELECT COUNT(*) FROM documents")
            row: Any = cur.fetchone()
            assert row[0] == 0
