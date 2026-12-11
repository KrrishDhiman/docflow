# DocFlow Learning Notes

## Phase 0: Setup & Monorepo Infrastructure — Explain it

### Overview
Phase 0 creates the DocFlow monorepo skeleton before business logic begins: Python 3.12 packaging with `uv`, strict linting/formatting (`ruff`), static typing (`mypy --strict`), automated tests (`pytest`), a Next.js App Router scaffold in `frontend/`, and a Docker Compose stack running PostgreSQL 16 (`pgvector`), Redis, MinIO, FastAPI, Celery worker, Flower, and Next.js.

### Details
- **What the thing does:** Keeps API, background worker, Next.js frontend, Postgres RLS bootstrap SQL, GCP/VM deployment manifests, synthetic evaluation sets, and benchmarks in one repo with reproducible lockfiles and CI.
- **Why we chose it:** `uv` + `ruff` + `mypy --strict` + `pgvector/pgvector:pg16` + Docker Compose ensures identical behavior locally and in GitHub Actions CI.
- **What else we could have used:** Poetry instead of `uv`, Qdrant/Pinecone instead of `pgvector`, or local disk instead of S3/MinIO.
- **Which component talks to which:** Browser -> Next.js (`:3000`) -> FastAPI (`:8000`) -> Postgres (`:5432`) & Redis (`:6379`), while direct uploads go Browser -> MinIO (`:9000`).

---

## Phase 1: Auth, Multi-Tenancy, and Postgres Row-Level Security — Explain it

### Overview
Phase 1 enforces strict workspace isolation using JWT + Argon2id password auth, Google OAuth, RBAC (`owner`, `admin`, `reviewer`, `viewer`), API keys, and PostgreSQL Row-Level Security (`FORCE ROW LEVEL SECURITY`) executed under a restricted `docflow_app` (`NOBYPASSRLS`) database role.

### Details
- **What the thing does:** Every request authenticates the caller (`Principal`), opens a transaction, executes `SELECT set_config('app.tenant_id', :tid, true)`, and runs queries that Postgres automatically filters by `tenant_id`.
- **Why we chose it:** Application-level `WHERE tenant_id = ...` clauses can be forgotten in a single query; `FORCE ROW LEVEL SECURITY` with a `NOBYPASSRLS` runtime role makes Postgres a second fail-closed security lock.
- **What else we could have used:** Managed auth (Clerk/Auth0) or separate schemas/databases per tenant (higher operational overhead at early scale).
- **Which component talks to which:** FastAPI auth routes verify Argon2 passwords / Google OIDC tokens -> issue JWTs -> `get_tenant_db` sets `app.tenant_id` on Postgres `AsyncSession` -> all ORM/SQL queries run isolated per tenant.

---

## Phase 2: Direct Uploads & Object Storage — Explain it

### Overview
Phase 2 enables large PDF and image uploads directly from the browser to MinIO/S3 via short-lived presigned PUT URLs, followed by server-side magic-byte MIME sniffing and SHA-256 duplicate detection.

### Details
- **What the thing does:** `POST /documents/upload-url` returns a 5-minute presigned URL pointing to `S3_PUBLIC_ENDPOINT_URL`; after the browser uploads bytes directly, `POST /documents/{id}/complete` verifies the file signature (`%PDF-`, PNG, JPEG, WEBP), checks `(tenant_id, sha256)` uniqueness, and enqueues a Celery job.
- **Why we chose it:** Streaming multi-megabyte PDFs through FastAPI ties up web workers; presigned URLs offload file transfer to object storage while magic-byte sniffing prevents disguised uploads.
- **What else we could have used:** Multipart uploads buffered through FastAPI to local disk.
- **Which component talks to which:** Browser -> FastAPI (`/upload-url`) -> Browser `PUT` -> MinIO -> Browser (`/complete`) -> FastAPI reads head/bytes from MinIO -> Postgres (`documents`, `jobs`) -> Redis/Celery.

---

## Phase 3: Document Parsing & OCR Fallback — Explain it

### Overview
Phase 3 extracts structured text, tables, normalized bounding boxes `[x0, y0, x1, y1]`, and PNG page previews from digital PDFs using PyMuPDF + pdfplumber, automatically falling back to Tesseract OCR on scanned PDFs and uploaded images.

### Details
- **What the thing does:** Pages with fewer than 25 non-whitespace text characters are flagged `is_scanned=True` and routed through Tesseract OCR (`pytesseract.image_to_data`), producing word-level normalized bounding boxes so extracted invoice fields highlight accurately on the review UI regardless of zoom.
- **Why we chose it:** PyMuPDF gives fast digital text and bounding boxes, `pdfplumber` improves table extraction, and Tesseract handles free local OCR behind an interface that can swap in vision LLMs.
- **What else we could have used:** Cloud-only OCR (AWS Textract, Google Document AI) or Docling.
- **Which component talks to which:** Celery worker fetches PDF/image bytes from MinIO -> `parse_document_bytes` -> uploads PNG page previews back to MinIO -> passes parsed chunks and word boxes downstream.

---

## Phase 4 & 5: Structured Extraction, Repair Loop, LangGraph & Celery — Explain it

### Overview
Phases 4 and 5 orchestrate classification, Pydantic-validated structured extraction, deterministic arithmetic checks, a 2-attempt repair loop, and confidence-based human routing inside a durable LangGraph state machine backed by `PostgresSaver` checkpoints and Celery workers.

### Details
- **What the thing does:** `parse -> classify -> extract -> validate -> (repair) -> route` runs inside Celery (`acks_late=True`, `task_reject_on_worker_lost=True`). Every graph superstep saves a checkpoint keyed by `thread_id = document_id`. If a worker crashes mid-job, the retried task calls `graph.invoke(None, config)` to resume without repeating finished LLM calls, while identical `(tenant_id, sha256, prompt_version)` documents hit the idempotent cache at $0 LLM cost.
- **Why we chose it:** LLMs make confident arithmetic mistakes (`subtotal + tax != total`) and documents may contain prompt injections; wrapping untrusted text in `<DOCUMENT_TEXT>`, validating with deterministic Python code, and granting zero write tools catches errors before human review.
- **What else we could have used:** A plain Python pipeline with manual status columns (benchmarked in E1) or Arq instead of Celery.
- **Which component talks to which:** Redis broker delivers task -> Celery worker acquires per-document Redis lock -> LangGraph executes nodes calling LLM provider + `PostgresSaver` -> `route` writes `extractions`, `line_items`, `chunks` (with embeddings), and enqueues webhooks.

---

## Phase 6: Split-Pane Review UI & Keyboard Workflows — Explain it

### Overview
Phase 6 delivers the Next.js App Router human-in-the-loop review interface pairing a `react-pdf` bounding-box viewer on the left with an editable confidence-badged invoice form on the right.

### Details
- **What the thing does:** Focusing any field highlights its normalized `[x0, y0, x1, y1]` box on the PDF/page preview; `Alt+N` jumps straight to the lowest-confidence field; `Ctrl+Enter` approves; and every human edit is recorded in `field_corrections` to measure accuracy over time and generate future eval labels.
- **Why we chose it:** Next.js App Router + TanStack Query + React Hook Form + Zod provides fast typed state updates and matches standard SaaS frontend stacks.
- **What else we could have used:** Plain Vite + React SPA or separate PDF annotation tool.
- **Which component talks to which:** Browser loads PDF via presigned MinIO GET URL -> edits/approves via `PATCH /extractions/{id}` and `POST /extractions/{id}/approve` -> FastAPI logs `field_corrections` and enqueues webhooks.

---

## Phase 7: HMAC Webhooks, API Keys & Exports — Explain it

### Overview
Phase 7 sends `HMAC-SHA256` signed webhook events (`X-DocFlow-Signature`) with exponential-backoff retries and unique `event_id` idempotency, alongside scoped `X-API-Key` machine authentication and CSV/JSON exports.

### Details
- **What the thing does:** Document approvals, rejections, failures, and test pings create `webhook_deliveries` constrained by `UNIQUE (endpoint_id, event_id)` and dispatch via Celery with `2^attempts` backoff up to 5 attempts.
- **Why we chose it:** Receivers can cryptographically verify payload authenticity and timestamp freshness while deduplicating retries safely via `X-DocFlow-Event-Id`.
- **What else we could have used:** Synchronous HTTP calls in request handlers (unreliable when customer endpoints time out) or polling-only integration.
- **Which component talks to which:** FastAPI / LangGraph `route` writes `webhook_deliveries` -> Celery `deliver_webhook_task` signs payload and POSTs to customer URL -> records HTTP status/error in Postgres.

---

## Phase 8 & 9: Hybrid RAG, SQL Ask Agent & Window-Function Analytics — Explain it

### Overview
Phases 8 and 9 pair hybrid search (`pgvector` HNSW + Postgres `tsvector` GIN merged via Reciprocal Rank Fusion and reranking) with an Ask agent that routes numeric totals to read-only SQL and qualitative lookups to cited document chunks, plus CTE/window-function analytics dashboards.

### Details
- **What the thing does:** `GET /search` combines semantic vectors and keyword rank via `1/(60+rank)` RRF; `POST /ask` streams SSE tokens with citations (`document_id`, `filename`, `page`, `bbox`); `/analytics/*` runs `RANK() OVER`, cumulative `SUM() OVER`, `LAG`, and 7-day rolling accuracy windows directly in Postgres.
- **Why we chose it:** Vector retrieval cannot reliably sum numbers across dozens of invoices, whereas validated read-only `SELECT` SQL inside an RLS-scoped transaction computes exact totals while hybrid RAG handles unstructured text and exact invoice codes (`INV-2043`).
- **What else we could have used:** Standalone vector database (Pinecone/Qdrant) or pure RAG for arithmetic questions (shown inferior in `docs/RESULTS.md`).
- **Which component talks to which:** Next.js `/ask` and `/analytics` -> FastAPI -> Postgres (`chunks` HNSW/GIN indexes, `extractions`, `field_corrections` under RLS) -> SSE stream / Recharts visualizations.

---

## Phase 10, 11 & 12: Synthetic Evals, Benchmarks, Deployment, MCP & Connectors — Explain it

### Overview
Phases 10–12 complete the lifecycle with a 130-document synthetic dataset (`train_80`, untouched `test_20`, `receipts_30`), reproducible `evals/run_eval.py` and `bench/run_all.py` scripts, GitHub Actions CI/CD, GCP Cloud Run + VM Caddy deployment configs, Playwright E2E tests, an MCP server (`mcp_server.py`), and Google Drive / email ingestion connectors.

### Details
- **What the thing does:** Generates exact-labeled invoices and scanned/rotated variants with zero personal PII, benchmarks repair loops, search modes, and crash recovery in Postgres, and exposes tenant-scoped search/extraction tools over MCP.
- **Why we chose it:** Every accuracy, recall, and reliability metric in `docs/RESULTS.md` and `README.md` is backed by a deterministic, re-runnable script rather than guessed numbers.
- **What else we could have used:** Manual spot-checks or ad-hoc notebooks without held-out split discipline.
- **Which component talks to which:** `Makefile` / GitHub Actions invokes `ruff`, `mypy`, `pytest`, `vitest`, `next build`, `evals/run_eval.py`, and `bench/run_all.py` -> writes `docs/RESULTS.md` and `bench/results.json`.
