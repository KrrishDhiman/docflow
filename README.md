# DocFlow — AI Document Processing SaaS

**PDFs and scanned invoices in; validated, human-reviewed structured data, signed webhooks, analytics, and cited Q&A out.**

DocFlow is a multi-tenant Intelligent Document Processing (IDP) platform built on FastAPI, PostgreSQL 16 (`pgvector` + Row-Level Security), Celery, Redis, LangGraph (`PostgresSaver` checkpoints), and Next.js App Router.

---

## The Problem

Accounts-payable and operations teams receive thousands of invoices and receipts as digital PDFs and noisy scans. Re-typing line items into ERP/accounting software is slow and error-prone, while naive LLM extraction makes confident arithmetic mistakes (`subtotal + tax != total`), lacks auditability, and mixes tenant data unless isolation is enforced at the database layer.

---

## Architecture

```text
Browser (Next.js App Router)
   | 1. Request presigned PUT URL -> PUT file directly to object storage
   v
[Object Storage: MinIO locally / S3 or GCS in cloud]
   | 2. POST /documents/{id}/complete (magic-byte sniff + SHA-256 deduplication)
   v
[API: FastAPI] --3. Save document + job (Postgres RLS via docflow_app NOBYPASSRLS)--> [PostgreSQL 16 + pgvector]
   | 4. Enqueue process_document(document_id, tenant_id)
   v
[Redis] --5. Celery worker (acks_late + reject_on_worker_lost)--> [LangGraph Pipeline]
                                                                       | 6. Checkpoint per step (thread_id = document_id):
                                                                       |    parse -> classify -> extract -> validate -> repair -> route
                                                                       v
[PostgreSQL: extractions, line_items, chunks (HNSW + GIN), checkpoints]
   | 7. Split-pane review UI (PDF bounding-box highlights + field corrections log)
   | 8. Approve -> HMAC-SHA256 webhook deliveries with exponential backoff
   +-- 9. Search & Ask: Read-only SQL router (totals/counts) + Hybrid RRF RAG (citations)
```

---

## Quickstart (3 Commands)

> Requires Docker Desktop / Engine + Compose. Runs zero-cost `LLM_PROVIDER=demo` mode out of the box (add `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GOOGLE_API_KEY` in `.env` for live frontier LLMs).

```bash
cp .env.example .env
docker compose up --build -d
open http://localhost:3000   # API docs: http://localhost:8000/docs · Flower: http://localhost:5555
```

---

## Key Design Decisions

Every architectural trade-off is benchmarked behind a shared interface in [`bench/run_all.py`](bench/run_all.py) and documented in `docs/decisions/`:

- [ADR 000: SQLAlchemy 2.0 ORM vs Raw SQL for Analytics & Search](docs/decisions/000-orm-vs-raw-sql.md)
- [ADR 001 (E1): LangGraph Checkpointed Pipeline vs Plain Function](docs/decisions/001-pipeline-langgraph-vs-plain.md)
- [ADR 002 (E2): Multi-Provider LLM Routing (Demo / OpenAI / Anthropic / Gemini)](docs/decisions/002-llm-providers.md)
- [ADR 003 (E3): PyMuPDF + pdfplumber vs Tesseract OCR Fallback](docs/decisions/003-parsing-pymupdf-vs-ocr.md)
- [ADR 004 (E4): Chunk Size (300 vs 600 Tokens) & Embeddings](docs/decisions/004-embeddings-and-chunking.md)
- [ADR 005 (E5): Hybrid Search (Vector vs FTS vs RRF vs Cross-Signal Reranker)](docs/decisions/005-hybrid-search-and-reranker.md)
- [ADR 006 (E6): Human Review Status vs LangGraph Interrupt](docs/decisions/006-human-review-status-vs-interrupt.md)
- [ADR 007 (E7): Background Queue (Celery + Flower vs Arq)](docs/decisions/007-queue-celery-vs-arq.md)
- [ADR 008 (E8): Live UI Updates (SSE vs Conditional Polling)](docs/decisions/008-live-updates-sse-vs-polling.md)

---

## What Is Automated vs What Needs a Human

- **Automated:** Direct presigned upload & magic-byte MIME verification, SHA-256 duplicate detection, PyMuPDF/Tesseract OCR parsing with normalized `[x0, y0, x1, y1]` bounding boxes, document classification, schema-validated extraction, deterministic arithmetic checks, 2-try repair loop, hybrid indexing (`pgvector` HNSW + `tsvector` GIN), HMAC-signed webhook retries, and SQL/RAG question routing.
- **Human-in-the-loop:** Any extraction failing validation checks or falling below the confidence threshold (`0.85`) routes to `needs_review`. Reviewers inspect highlighted boxes side-by-side with the PDF, fix fields (logged to `field_corrections` for evals and accuracy tracking), and approve or reject.

---

## Reproducible Evaluation Results

All numbers below come directly from [`evals/run_eval.py`](evals/run_eval.py) (`docs/RESULTS.md`) and [`bench/run_all.py`](bench/run_all.py) (`bench/results.json`) running against PostgreSQL 16 + `pgvector` and Tesseract 5.5 in `LLM_PROVIDER=demo` mode:

| Benchmark | Sample / Scope | Measured Result |
|---|---|---|
| Held-out Extraction (`test_20`) | 20 synthetic invoices (incl. rotated/blurred scans) | **100.0%** field & doc accuracy (p50 `17.86 ms`, p95 `419.0 ms`), demo rule-based reader |
| Development Extraction (`train_80`) | 80 synthetic invoices (6 layouts) | **100.0%** field & doc accuracy, demo rule-based reader |
| POS Receipts (`receipts_30`) | 30 synthetic receipts | **100.0%** field & doc accuracy |
| Repair Loop Ablation | 20 injected total misreads | **0.0%** without repair -> **100.0%** with re-read repair |
| Hybrid Search (`hybrid_rerank`) | 17 RAG queries / 35 docs | **0.941** Recall@5, **0.941** MRR (vs `0.765` vector, `0.176` FTS recall) |
| SQL vs Vector Ask Routing | 32 Q&A pairs | **100.0%** routing accuracy; **96.88%** answer accuracy (numeric questions without SQL router: **66.67%**) |
| Crash Recovery & Webhooks | 20 simulated mid-pipeline crashes | **20/20** completed, **0** repeated `extract` LLM calls, **0** duplicate webhooks |

Reproduce from a running stack with:

```bash
make eval
make bench
```

---

## Limits & Future Work

- **Synthetic dataset:** Evaluation PDFs and scans (`evals/data/`) are generated deterministically via `Faker`, `reportlab`, and `Pillow` with zero personal PII; real-world vendor scans exhibit broader table and handwriting variance.
- **Demo vs paid LLMs:** Default `LLM_PROVIDER=demo` evaluates deterministic rule-backed extraction at `$0.00` cost; configure external provider API keys to benchmark GPT-4o / Claude / Gemini accuracy vs cost.
- **Next steps:** Per-vendor few-shot prompt examples mined from `field_corrections`, batch multi-file ZIP ingest, and OpenTelemetry span exporters wired to Grafana Tempo.

---

## Repo Map

```text
docflow/
├── backend/
│   ├── alembic/                 # Alembic migrations + FORCE ROW LEVEL SECURITY policies
│   ├── src/docflow/
│   │   ├── api/routes/          # Auth, Documents, Extractions, Search/Ask, Webhooks/Keys, Analytics, Connectors
│   │   ├── core/                # Config, Argon2/JWT/HMAC security, Redis rate limiter, structlog PII redaction
│   │   ├── db/                  # SQLAlchemy 2.0 models, async/sync RLS sessions, LangGraph checkpoint bootstrap
│   │   ├── pipeline/            # LangGraph state graph with PostgresSaver checkpointer
│   │   ├── prompts/             # Versioned prompt files with untrusted-data prompt-injection defenses
│   │   ├── services/            # S3/MinIO, PyMuPDF+Tesseract parser, LLM adapters, validator, embeddings, hybrid RAG, Ask
│   │   ├── worker/              # Celery app (acks_late, reject_on_worker_lost) & tasks
│   │   └── mcp_server.py        # MCP server exposing tenant-scoped search & extraction tools
│   └── tests/                   # Unit tests + live Postgres RLS & crash-recovery integration suite
├── frontend/
│   ├── src/app/                 # Next.js App Router pages (login, register, documents, review, ask, analytics, settings)
│   ├── src/components/          # AppShell, PdfHighlightViewer (react-pdf + normalized bounding-box overlays)
│   └── e2e/                     # Playwright end-to-end browser tests
├── evals/                       # 130-doc synthetic dataset generator & automated eval runner
├── bench/                       # Benchmark scripts for Experiments E1-E8
├── docs/
│   ├── BLUEPRINT.md             # Project blueprint
│   ├── LEARNING.md              # Phase-by-phase "Explain it" architectural notes
│   ├── RESULTS.md               # Generated evaluation output
│   └── decisions/               # ADRs 000-008 backed by bench/ & evals/
├── infra/
│   ├── postgres/init-rls.sql    # Restricted docflow_app (NOBYPASSRLS) role bootstrap
│   ├── vm/                      # Production Docker Compose + Caddy HTTPS config
│   └── gcp/                     # Cloud Run API/worker YAML + deploy script
└── .github/workflows/           # CI (lint, mypy, Postgres+pgvector tests, Vitest, Next build, Compose check) & CD
```
