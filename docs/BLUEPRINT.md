# DocFlow: AI Document Processing SaaS (Project Blueprint)

Working name DocFlow. Rename freely.

By Krrish Dhiman. Built with a coding agent on the standard industry stack, then read, understood and defended by me.

## How to use this document

1. Read Parts 1 to 3 until you can explain the project in 60 seconds with no notes.
2. Give the coding agent the briefing in Part 9, then one phase from Part 7 at a time.
3. After each phase, read the code, run the tests and read the agent's 'Explain it' notes in docs/LEARNING.md.
4. Every number on the CV must come from a script in the repo that you can re-run.
5. The Phase 0 repo (uv, ruff, mypy, pytest, pre-commit, Docker Compose, CI) is reused as is. Replace the old runtime BLUEPRINT.md with this file.

## Part 1. Overview (start here)

**One sentence.** A web app where a company uploads documents (invoices first), an AI pulls out the key fields, a person checks and fixes them, the clean data is sent to other systems, and users can ask questions across all their documents.

**The problem.** Companies receive thousands of invoices, bills and forms as PDFs and photos. Staff retype the data into accounting or ERP tools. That is slow, costly and full of typos. The job of this product: PDF in, checked structured data out. In industry this is called Intelligent Document Processing (IDP).

**Is it a RAG project?** Partly. It has two different AI jobs:

- **Extraction (the core, about 75% of the work).** Read one document and fill a fixed form: vendor, date, total, line items. This is structured extraction with an LLM, plus validation and human review. It is not RAG, because nothing is retrieved from other documents.
- **Q&A across documents (about 25%).** 'How much did we pay Acme in March?' This part is RAG: split documents into chunks, embed them, retrieve the best chunks, answer with citations. For totals and counts it also uses SQL over the extracted fields, because SQL is more accurate than retrieval for sums.

How to describe it: an AI document-processing platform with human review and RAG-based Q&A.

**Where this is used in real life.** Accounts-payable teams, logistics, insurance claims, healthcare forms, order entry. Real products in this space: Rossum, Nanonets, Docparser, Google Document AI, AWS Textract, Azure Document Intelligence. The Perceptive Labs listing you saw (invoices, PDFs, Tally, Zoho, ERP integrations) is almost this exact product.

**Listings it matches.** Perceptive Labs (React, Next.js, TypeScript, FastAPI, Postgres, SQLAlchemy, Pydantic, file uploads, PDFs, invoices, background jobs, webhooks, Docker, GCP Cloud Run, Cloud SQL, Cloud Storage, Secret Manager), Comena (documents from email to ERP, Python, TypeScript, Postgres), MindLoom (RAG and data pipelines) and Elip AI (LLMs, SQL, retrieval).

**The life of one document (the circuit).**

```
 Browser (Next.js)
   | 1. ask API for an upload link, then PUT the file straight to storage
   v
 [Object storage: MinIO locally, S3 or Cloud Storage in the cloud]
   | 2. browser tells the API 'upload done'
   v
 [API: FastAPI] --3. save document row (status: uploaded)--> [Postgres]
   | 4. enqueue job process_document(document_id)
   v
 [Redis queue] --5. a worker takes the job--> [Celery worker]
                         | 6. run the LangGraph pipeline, checkpoint saved after every step:
                         |    parse -> classify -> extract -> validate -> repair -> route
                         |    (calls: PyMuPDF or OCR, LLM provider, Postgres)
                         | 7. save extraction (status: needs_review or auto_approved)
                         v
 [Postgres: extractions, chunks, embeddings]
   | 8. reviewer opens the review screen: PDF on the left, editable form on the right
   | 9. reviewer corrects fields and clicks Approve
   v
 [API] --10. enqueue webhook delivery--> [Celery] --11. signed POST with retries--> customer system
   |
   +-- 12. 'Ask' box: an agent picks SQL (for totals) or vector search (for text) and answers with citations
```

If the worker dies at step 6, the job is retried and the pipeline continues from the last checkpoint, so you don't pay twice for the same LLM calls.

## Part 2. Key ideas, simply

- **IDP.** Turning messy documents into clean data.
- **Text layer vs scan.** A digital PDF has real text inside. A scan is a picture and needs OCR (reading text from an image).
- **Bounding box.** The rectangle on the page where a piece of text sits. We save it so the review screen can highlight where each field came from.
- **Structured output.** Forcing the LLM to answer in a fixed JSON shape defined by a Pydantic model, so the result can be validated.
- **Validation.** Plain code that checks the LLM's answer: do the line items add up to the total, is the date valid, is the currency known. LLMs make confident mistakes, and code catches them.
- **Repair loop.** If validation fails, send the errors back to the LLM and ask again, at most twice.
- **Confidence and routing.** Each field gets a score (from the checks and the LLM's own report). A low score sends the document to a human.
- **Human-in-the-loop.** A person verifies uncertain results. Their corrections are saved and become test data.
- **Multi-tenancy.** Many customers (tenants) share one app, and none can see another's data. Every table has a tenant\_id.
- **Row-Level Security (RLS).** A Postgres feature that adds a filter to every query automatically (only rows with my tenant\_id). It is the second lock behind your app code.
- **Presigned URL.** A temporary link that lets the browser upload or download one file directly to or from storage, so big files never pass through your API.
- **Queue, worker, job.** The API drops a job on a queue and replies at once. A worker picks it up and does the slow work in the background.
- **Checkpoint.** A saved snapshot of the pipeline's state after each step. If the process dies, restart from the last snapshot.
- **Idempotency.** Doing the same request twice has the same effect as doing it once. Needed for retries and webhooks.
- **Retry with backoff.** Try again after 2 seconds, then 4, then 8, so a struggling service isn't hammered. Jobs that keep failing stay in a failed table (a dead-letter list) for you to inspect.
- **Webhook and HMAC signature.** Your app calls the customer's URL when something happens. The body is signed with a shared secret so they can verify it came from you.
- **Embedding.** A list of numbers that captures the meaning of a text. Similar meanings give nearby numbers.
- **Vector search vs full-text search.** Vectors find meaning ('invoice from the paint supplier'). Full-text finds exact words ('INV-2043'). Hybrid search uses both.
- **Reciprocal Rank Fusion (RRF).** A simple way to merge two ranked lists into one.
- **Reranker.** A small model that re-orders the top results more carefully.
- **Citation.** Every answer points to the document, page and highlighted box it came from.
- **Ground truth and field-level accuracy.** The known-correct answers for a test set, and the percentage of fields the system got right.
- **Prompt injection.** A document can contain text like 'ignore your instructions'. Treat document text as untrusted data: validate outputs and give the LLM no dangerous tools.

## Part 3. The components (what, why, who it talks to)

- **Web app (Next.js).** Login, upload page, document list, review screen, search and Ask page, analytics, settings (API keys, webhooks). Talks to the API only.
- **API (FastAPI).** The front door and the only thing the browser talks to. Checks the login, enforces the tenant, creates jobs, serves data. Talks to Postgres, Redis and object storage.
- **Worker (Celery).** Runs background jobs: processing, embedding, webhook delivery. Talks to Redis (queue), Postgres, storage and LLM providers.
- **Pipeline (LangGraph).** The step-by-step flow for one document, run inside a worker. State is saved in Postgres after every step.
- **Postgres.** Everything durable: users, tenants, documents, extractions, chunks and embeddings (pgvector), checkpoints, webhook logs.
- **Redis.** The job queue and rate-limit counters. Nothing important lives only in Redis.
- **Object storage.** Original files and page images. MinIO locally, S3 or Cloud Storage in production.
- **Search and Ask service.** Part of the API: chunk lookup, hybrid search and the question-answering agent.
- **Webhook sender.** A Celery task that signs and posts events, retries, and logs every attempt.
- **Analytics.** SQL queries (CTEs, window functions) over approved data, shown as charts.
- **Eval harness.** A script that runs the pipeline on a labelled set and prints accuracy, cost and speed.
- **Observability.** Structured logs, Sentry for errors, Langfuse or LangSmith for LLM traces, Flower for Celery.

## Part 4. Tech stack: choice, what it does, why, alternatives, why not

Rule: use the technology most often requested in listings, unless a measured test says otherwise. For anything unsure, build both, measure, and record the result in docs/decisions/.

- **Python 3.12 + FastAPI.** Python is the language of the AI ecosystem and FastAPI is the modern typed web framework. Both are requested in your listings. Alternatives: Django REST Framework, Flask, Node/Express. Why not: Django is heavier than needed, Flask has weaker typing and async, and Node would drop Python from the CV.
- **Pydantic v2.** Defines the shapes of API bodies, LLM output and config, and validates them. It also produces the JSON schema the LLM must follow. Alternatives: dataclasses, marshmallow. Why not: Pydantic is the standard in FastAPI and LLM tooling.
- **PostgreSQL 16.** One database for relational data, JSON, full-text search and vectors. Alternatives: MySQL, MongoDB, separate vector databases (Pinecone, Qdrant). Why not: Postgres covers everything with one service, and SQL is the most requested skill.
- **pgvector.** A Postgres extension that stores embeddings and finds the nearest ones. Use the pgvector/pgvector:pg16 Docker image. Alternatives: Qdrant, Chroma, Pinecone. Why not: one fewer service to run, and tenant filtering is a plain SQL WHERE.
- **SQLAlchemy 2.0 + Alembic.** The ORM maps tables to Python classes, and Alembic versions the schema changes. Both appear in listings. Alternatives: raw SQL, SQLModel, Prisma, Django ORM. Use raw SQL for the analytics and search queries and the ORM for the rest, and write down why. Use async sessions in the API and sync sessions in Celery workers, sharing the same models.
- **Redis.** The broker for Celery and storage for rate-limit counters. Alternatives: RabbitMQ, SQS. Why not: Redis is the most common pairing with Celery, and you already know it.
- **Celery (+ Flower).** The most widely used Python background-job system, and it appears in listings. Set acks\_late and reject-on-worker-lost so a killed worker's job runs again, and use autoretry with exponential backoff. Alternatives: Arq (simpler, async), Dramatiq, RQ, Temporal, FastAPI BackgroundTasks. Why not: BackgroundTasks die with the web process, and the others are less requested. Try Arq only if Celery's setup slows you down badly.
- **LangGraph with the Postgres checkpointer.** LangGraph runs a pipeline as a graph of steps with shared state, and the Postgres checkpointer saves that state after each step so a job can resume. This is the agent part of the product and a popular listing keyword. Alternatives: a plain Python function with manual status columns, LlamaIndex Workflows, PydanticAI, Temporal. Why not: a plain function is the fallback if LangGraph gets in the way (try both on the extraction step, E1). Read the current LangGraph docs for the exact checkpointer setup, because the API changes.
- **LangChain model wrappers (langchain-openai, langchain-anthropic).** One interface for several LLM providers, with structured output built in. Alternatives: raw provider SDKs, LiteLLM, Instructor. Why not: wrappers keep the graph code simple and match listings. Keep prompts in files with a version string.
- **LLM providers.** Use at least two (for example one OpenAI and one Anthropic or Gemini model) behind one adapter: a cheap model for classification and a stronger one for hard extraction. Compare them in the evals (E2). Pick by measured accuracy per rupee, and check current model names and prices before you start.
- **PyMuPDF (+ pdfplumber).** Reads digital PDFs: text, positions and page images. pdfplumber is better for tables. Alternatives: pypdf, pdfminer, Docling, Unstructured, LlamaParse. Why not: PyMuPDF is fast and gives bounding boxes. Try Docling on hard layouts (E3).
- **OCR: Tesseract (pytesseract).** Free, standard OCR for scans. Alternatives: PaddleOCR, EasyOCR, cloud OCR (Document AI, Textract, Azure), or sending the page image straight to a vision-capable LLM. Not decided: test Tesseract plus a text LLM against a vision LLM (E3) and use the one with better accuracy per cost.
- **Object storage: MinIO locally, S3 or Cloud Storage in production.** MinIO speaks the S3 API, so the same code (boto3) works everywhere. Alternatives: local disk, database blobs. Why not: disk breaks when you add servers, and blobs bloat Postgres.
- **Auth: your own JWT + Google OAuth.** Passwords hashed with argon2, short-lived access tokens plus refresh tokens, Google sign-in via Authlib, and roles (owner, admin, reviewer, viewer). It is a visible CV item that most students skip. Alternatives: Clerk, Auth0, Supabase Auth, Auth.js, Keycloak. Why not: managed services are faster but hide the parts interviewers ask about. If time runs out, switch to a managed provider and say so.
- **Next.js (App Router) + TypeScript + Tailwind + shadcn/ui.** The most requested frontend stack in your listings. Add TanStack Query for data fetching, React Hook Form + Zod for forms, react-pdf (pdf.js) for the PDF viewer, and Recharts for charts. Alternatives: plain React with Vite (your whiteboard), Vue, Angular. Why not: listings ask for Next.js, and you need the practice.
- **Embeddings.** Try a hosted model (for example OpenAI's text-embedding-3-small) against a local open model (bge-small or e5 via sentence-transformers). Compare retrieval recall and cost (E4).
- **Reranker (optional).** A cross-encoder such as a bge reranker, or a hosted one such as Cohere Rerank. Add it only if the evals show a gain.
- **Observability.** structlog for logs, Sentry for errors, Langfuse (open source) or LangSmith for LLM traces. OpenTelemetry is a stretch goal.
- **Docker Compose + GitHub Actions.** Already set up in Phase 0. Extend with MinIO, a Celery worker, Flower and the pgvector image.
- **Cloud: GCP.** Your Perceptive Labs listing names Cloud Run, Cloud SQL, Cloud Storage, IAM and Secret Manager. Alternatives: AWS (ECS, RDS, S3), Fly.io, Railway, a single VM. See Part 12.
- **Testing: pytest, httpx, Playwright, Vitest.** Backend unit and API tests, one end-to-end browser flow, a few frontend component tests.

## Part 5. Data model (Postgres)

Every table below has tenant\_id and an RLS policy, except tenants and users themselves.

- **tenants:** id, name, created\_at.
- **users:** id, email (unique), password\_hash (null for Google-only), google\_sub, created\_at.
- **memberships:** user\_id, tenant\_id, role (owner, admin, reviewer, viewer).
- **documents:** id, tenant\_id, uploaded\_by, filename, storage\_key, sha256, mime\_type, page\_count, status (uploaded, processing, needs\_review, approved, rejected, failed), doc\_type (invoice, receipt, other), error, created\_at. Unique (tenant\_id, sha256) catches duplicate uploads.
- **extractions:** id, tenant\_id, document\_id, version, status (draft, needs\_review, approved, rejected), fields (jsonb: vendor, invoice\_number, date, currency, subtotal, tax, total), confidences (jsonb), model, prompt\_version, tokens\_in, tokens\_out, cost\_usd, latency\_ms, created\_at.
- **line\_items:** id, tenant\_id, extraction\_id, description, quantity, unit\_price, amount. Kept as rows so SQL analytics is easy.
- **field\_corrections:** id, tenant\_id, extraction\_id, field\_name, original\_value, corrected\_value, reviewer\_id, created\_at. Corrections become eval data.
- **chunks:** id, tenant\_id, document\_id, page, text, bbox (jsonb), embedding (vector), tsv (tsvector). Indexes: HNSW on embedding, GIN on tsv, btree on (tenant\_id, document\_id).
- **jobs:** id, tenant\_id, document\_id, celery\_task\_id, kind, status, attempts, last\_error, created\_at. A failed job stays here as the dead-letter record.
- **webhook\_endpoints:** id, tenant\_id, url, secret, events (text\[\]), active.
- **webhook\_deliveries:** id, endpoint\_id, event\_id (unique per endpoint, the idempotency key), payload, status, attempts, response\_code, next\_retry\_at.
- **api\_keys:** id, tenant\_id, name, key\_hash, last\_used\_at.
- **audit\_log:** id, tenant\_id, actor\_id, action, entity, entity\_id, created\_at.
- **LangGraph checkpoint tables:** created by the checkpointer's setup call. Use the document id as the thread id.

**RLS in plain words.** Each request starts a transaction and runs SET LOCAL app.tenant\_id = '\<uuid>'. Each policy says: only show rows where tenant\_id equals that setting. The app must connect as a normal database role, not the table owner or a superuser, because those skip RLS. Turn on FORCE ROW LEVEL SECURITY. Check the Postgres docs for the exact syntax.

## Part 6. API endpoints

- **Auth:** POST /auth/register, POST /auth/login, POST /auth/refresh, GET /auth/google, GET /auth/google/callback, GET /me.
- **Documents:** POST /documents/upload-url, POST /documents/{id}/complete, GET /documents, GET /documents/{id}, GET /documents/{id}/file-url, DELETE /documents/{id}, POST /documents/{id}/reprocess.
- **Extractions:** GET /documents/{id}/extraction, PATCH /extractions/{id}, POST /extractions/{id}/approve, POST /extractions/{id}/reject.
- **Search and Ask:** GET /search, POST /ask (streams the answer with citations).
- **Webhooks and keys:** CRUD /webhooks, POST /webhooks/{id}/test, CRUD /api-keys.
- **Analytics:** GET /analytics/spend-by-vendor, GET /analytics/monthly-spend, GET /analytics/accuracy.
- **Ops:** GET /healthz, GET /readyz.

## Part 7. Build phases and acceptance tests

Target 5 to 6 weeks with a coding agent. Finish each phase before starting the next. If time runs short, cut from the end, not the middle.

**Phase 0 (done, then extend).** Add MinIO, the pgvector image, a Celery worker and Flower to Compose. Add a Next.js scaffold in frontend/. Done when: docker compose up shows every service healthy and CI is green.

**Phase 1. Auth, tenants, RLS.** Register, login, refresh, Google OAuth, memberships and roles, RLS policies, a tenant-aware database session. Done when: a test logs in as tenant A and tenant B, and A gets 404 for every B document id on every endpoint.

**Phase 2. Upload and storage.** Presigned upload and download URLs, file type and size checks, SHA-256 duplicate check, a document list page. Done when: you can upload a PDF in the browser and see it in the list, and uploading it again is flagged as a duplicate.

**Phase 3. Parsing.** PyMuPDF text and bounding boxes, page images, scan detection (no text layer), OCR fallback. Save chunks with page and bbox. Done when: 20 sample files, digital and scanned, produce text with positions.

**Phase 4. Extraction as a plain function.** Pydantic invoice schema, a prompt file, structured output, validation rules (line items sum to the subtotal, subtotal plus tax equals the total, valid date and currency), and a repair loop (max 2 tries). Done when: the function runs on 20 invoices and prints field accuracy against the labels.

**Phase 5. Jobs and the LangGraph pipeline.** A Celery task, and a graph with the nodes parse, classify, extract, validate, repair and route. Add the Postgres checkpointer with thread id = document id, acks\_late, retries with backoff, a failed state, and idempotent re-runs (same file and prompt version returns the saved result). Done when: you kill the worker mid-job (docker kill) and the retried job resumes without repeating the finished LLM call, shown by the LLM call count in the logs.

**Phase 6. Review UI.** PDF viewer with highlighted boxes, an editable form with per-field confidence, approve and reject, corrections saved, keyboard shortcuts. Done when: a non-technical friend can review 5 invoices in a few minutes.

**Phase 7. Webhooks, API keys, export.** HMAC-signed outgoing webhooks, a delivery log with retries, API key auth for machine clients, CSV and JSON export. Done when: a test receiver verifies the signature and processes each event once, even when it returns errors twice first (it dedups by event id).

**Phase 8. RAG and Ask.** Chunking, embeddings, hybrid search (full-text plus vector, merged with RRF), citations, and an Ask agent with two tools: sql\_query\_extractions (read-only and tenant-scoped) and vector\_search. Done when: answers to 30 test questions cite the correct page, and numeric questions use SQL.

**Phase 9. Analytics.** Spend by vendor and by month, top vendors, accuracy over time from corrections. Use CTEs and window functions. Done when: the dashboard matches hand-checked numbers.

**Phase 10. Evals.** See Part 10. Done when: make eval regenerates docs/RESULTS.md.

**Phase 11. Ship.** Deploy (Part 12), CI/CD, Sentry, Langfuse, README, demo video, decision records. Done when: the public demo works and a stranger can run it from the README alone.

**Phase 12 (optional).** Google Drive import connector, an MCP server that exposes search and extraction as tools, a Playwright end-to-end test, email-in (forward an invoice to an address), OpenTelemetry.

## Part 8. Try both ways: experiments

When two options are close, implement both behind one interface, measure with a script in bench/, and write the winner in docs/decisions/NNN-title.md. If the results are close, pick the option more requested in listings.

- **E1 Pipeline:** LangGraph graph vs a plain function with status columns. Compare complexity, resume-after-crash behaviour and lines of code.
- **E2 Models:** at least two LLMs on the same set. Compare field accuracy, cost per document and p95 latency.
- **E3 Reading scans:** PyMuPDF text vs Tesseract OCR vs a vision LLM vs Docling. Compare accuracy and cost.
- **E4 Embeddings:** hosted vs local model, and chunk sizes (for example 300 vs 600 tokens). Compare recall@5.
- **E5 Search:** vector only vs full-text only vs hybrid vs hybrid plus reranker.
- **E6 Human review:** a simple needs\_review status vs LangGraph interrupt-and-resume. Compare complexity and robustness.
- **E7 Queue:** Celery vs Arq, only if Celery setup becomes painful.
- **E8 Live updates in the UI:** polling vs server-sent events.

## Part 9. Briefing prompt for the coding agent (paste this)

You are helping me build DocFlow, an AI document-processing SaaS. The blueprint is docs/BLUEPRINT.md. Follow it phase by phase.

Rules:

1. Do one phase at a time and stop for my review at the end of each. Tell me what you built and how to test it.
2. Before coding a phase, give me a plan in plain words and ask about anything unclear.
3. Use the standard stack in Part 4: FastAPI, Pydantic, SQLAlchemy 2 and Alembic, Postgres with pgvector, Redis, Celery, LangGraph with the Postgres checkpointer, Next.js and TypeScript. Before using LangGraph, Celery or Postgres RLS, read the current official docs and tell me which version you used.
4. Every database table except tenants and users has tenant\_id and an RLS policy. Add a test that proves tenant A cannot read tenant B data on every endpoint.
5. Keep files small and typed. Write tests with the code. Tests must never call paid APIs: use a fake LLM that returns scripted structured output.
6. When two options are close (Part 8), implement both behind an interface, benchmark them in bench/, and record the result in docs/decisions/.
7. Never invent a metric. Every number in the README must come from a script I can re-run.
8. Treat document text as untrusted input. Validate every LLM output with Pydantic. Give the LLM no tools that change data.
9. Never commit secrets or real personal documents. Provide .env.example.
10. After every phase, add an 'Explain it' section to docs/LEARNING.md: what it does, why we chose it, what else we could have used, which component talks to which, in simple words, overview first, then details.

## Part 10. Dataset, evals and the numbers

**Data (never use real personal documents).**

- Generate 100 synthetic invoices with Python (Faker for the content, reportlab or HTML-to-PDF for the layouts). Use 5 to 8 different layouts and add noise to some (rotation, blur, low resolution) to simulate scans. The generator writes the ground-truth JSON, so the labels are exact.
- Add 30 to 50 public sample receipts or invoices (public datasets such as SROIE or CORD for receipts, after checking their licence) and label a few by hand.
- Keep 20 files as a final test set that you never tune on.

**Extraction metrics.**

- Field-level accuracy (per field and overall), with fair comparison rules: amounts within a small tolerance, dates normalised, vendor names fuzzy matched.
- Document-level accuracy: the percentage of documents with every field correct.
- The percentage routed to human review, and the accuracy of the auto-approved ones. This is what matters in real use.
- Cost per document, p50 and p95 latency, and retries per document.
- The effect of the repair loop (with vs without) and of each OCR option (E3).

**Q&A metrics.** Write 30 to 40 questions with known answers. Measure retrieval recall@5 and MRR, answer correctness (check key facts by exact match, and use an LLM judge only after checking it against 20 hand-graded answers), and whether the cited page is right. Compare with and without SQL routing for numeric questions.

**Reliability test.** Kill the worker during 20 jobs. Report how many finished, how many LLM calls were repeated (should be near 0 thanks to checkpoints) and how many duplicate webhooks were received (should be 0).

**Report honestly.** Include sample sizes and limits in docs/RESULTS.md. Synthetic data is easier than real data, so say that.

## Part 11. Reliability and security

**Reliability (small pieces, big interview value).**

- Idempotent processing: the same file hash plus prompt version returns the stored result, with no new LLM call.
- Celery acks\_late and reject-on-worker-lost, retries with exponential backoff, and a failed state with the error stored.
- Timeouts on every LLM and storage call, a cost cap per document, and a monthly budget per tenant.
- Webhooks: event id as the idempotency key, HMAC signature, retries with backoff, and every attempt logged.
- Health and readiness endpoints, and structured logs with a request id on every line.

**Security.**

- Tenant isolation: app-level checks plus RLS, tested on every endpoint.
- Passwords hashed with argon2, short-lived access tokens, refresh tokens, and rate limits on login and upload.
- Upload checks: allowed types, a size limit, content sniffing, and no execution of file content.
- Presigned URLs expire in minutes, and storage keys include the tenant id.
- Prompt-injection defence: document text is data, outputs are schema-validated, and the LLM has no write tools.
- Secrets only from environment variables or Secret Manager. Redact personal data from logs.

## Part 12. Deployment and cost

- **Option A (fast, cheap): one VM with Docker Compose and Caddy for HTTPS.** It runs everything, including MinIO or a bucket. Good for a first public demo.
- **Option B (matches your listing): GCP.** API and web on Cloud Run, Postgres on Cloud SQL (it supports pgvector, verify the version), files in Cloud Storage, secrets in Secret Manager, and IAM service accounts per service. Celery workers need always-on processes, so use Cloud Run with minimum instances and CPU always allocated, or a small VM. Redis: Upstash or Memorystore. Costs and free tiers change, so check before you start and set billing alerts.
- Run Alembic migrations as a deploy step. Build and push images in GitHub Actions, and deploy on a tag.
- **Demo safety:** default to a demo mode with canned LLM responses so visitors cost nothing. A real-LLM mode needs login, a spend cap and rate limits.

## Part 13. README, demo and CV

**README order:** title and one line, demo GIF, the problem, architecture diagram, quickstart (3 commands), key decisions (link to docs/decisions/), what is automated vs what needs a human, results table with the command to reproduce it, limits and future work, repo map.

**Demo video (90 seconds):** upload 5 invoices (one scanned, one rotated), watch them process, review one with a highlighted field, approve it, show the webhook arriving, ask 'total spend with Acme in March?', show the analytics page, then kill the worker and show the job resuming.

**CV entry (fill the brackets only with measured numbers).**

*DocFlow: AI Document Processing SaaS | Python, FastAPI, PostgreSQL (pgvector), Celery, Redis, LangGraph, Next.js, TypeScript, Docker, GCP | Self Project*

- Built a multi-tenant platform that extracts structured data from invoices with LLMs: parsing and OCR, schema-validated output with a repair loop, and a human review screen with PDF highlighting; \[X\]% field accuracy on a \[N\]-document labelled set, with \[Y\]% of fields auto-approved at \[Z\]% accuracy.
- Isolated customer data with tenant\_id and Postgres Row-Level Security, verified by cross-tenant tests on \[N\] endpoints; implemented JWT and Google OAuth with role-based access.
- Made processing fault-tolerant with Celery retries and LangGraph Postgres checkpoints: \[N\] killed workers resumed with \[M\] repeated LLM calls; HMAC-signed idempotent webhooks with 0 duplicate deliveries in \[N\] tests.
- Built hybrid RAG search (pgvector plus full-text with rank fusion) and a SQL-routed Q&A agent with page citations; recall@5 of \[X\] on \[N\] questions; deployed with Docker, GitHub Actions CI and GCP Cloud Run.

**Skills section additions (only once truly used):** Python, FastAPI, PostgreSQL, SQL, pgvector, Redis, Celery, LangGraph, Next.js, TypeScript, Docker, GitHub Actions, GCP, pytest.

**Never claim:** 'production-ready', 'exactly-once', accuracy numbers without a script, or any tool you didn't use.

## Part 14. Questions you must be able to answer

1. **Is this a RAG project?** Two parts. Extraction is structured LLM extraction with validation and review. Q&A is RAG plus SQL.
2. **Why validate with code when the LLM is smart?** LLMs make confident mistakes. Sums, dates and formats are cheap to check exactly.
3. **How do you stop one customer seeing another's data?** tenant\_id on every table, RLS as a second lock, a non-owner database role, and tests on every endpoint.
4. **What happens if the worker dies halfway?** The job is retried and the LangGraph checkpoint lets it continue without repeating finished steps. The same file and prompt version is idempotent.
5. **Why a queue and not just do it in the request?** Extraction takes seconds to minutes, so the API replies at once and a worker does the work, with retries.
6. **Why hybrid search?** Vectors find meaning and full-text finds exact codes like invoice numbers. RRF merges both.
7. **Why SQL for totals instead of RAG?** Retrieval returns a few chunks and the LLM can't reliably add numbers, while SQL sums exactly.
8. **How do you measure accuracy?** A labelled set, field-level matching rules, a held-out test set, and a re-runnable script.
9. **Why Postgres for vectors and not Pinecone?** One service, the tenant filter is a plain WHERE, and it is good enough at this scale. I'd revisit it at much larger scale.
10. **How do you handle prompt injection?** Document text is untrusted, outputs must pass a Pydantic schema, and the LLM can't write data.
11. **How do you control LLM cost?** A cheap model for classification, caching by file hash, a cost cap per document, and a tenant budget.
12. **What would you improve next?** Per-vendor few-shot examples, learning from corrections, batch processing, observability dashboards.

## Part 15. Mistakes to avoid

- Starting with the Ask feature. Extraction, review and reliability come first.
- Using only digital PDFs. Add scanned and rotated ones early, or the numbers will look better than reality.
- Letting the LLM do arithmetic. Validate with code.
- Skipping the tenant-isolation tests. They are your best interview story.
- Tuning prompts on the test set. Keep 20 files untouched.
- Polishing every screen. A thin working slice of each feature beats one perfect one.
- Claiming numbers before measuring them, or listing tools you can't explain in three questions.
- If time runs short, cut Phase 12, then Phase 9, then reranking. Never cut the evals.
