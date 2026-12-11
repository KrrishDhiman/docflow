# ADR 000: SQLAlchemy 2.0 ORM vs Raw SQL for Analytics and Search

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
DocFlow handles standard CRUD operations (users, tenants, documents, extractions, webhooks, API keys) alongside complex multi-CTE window-function analytics (`RANK() OVER`, rolling 7-day accuracy windows, cumulative spend) and pgvector cosine distance + `tsvector` GIN hybrid search.

## Decision
Use **SQLAlchemy 2.0 ORM** (sharing models across async FastAPI sessions and sync Celery worker sessions) for CRUD and transactional workflows, and **parameterized raw SQL (`sqlalchemy.text`)** for `/analytics/*`, `/search`, and read-only `/ask` SQL queries.

## Rationale
- Sharing ORM models eliminates schema drift between API and Celery workers while retaining strict mypy typing.
- PostgreSQL `pgvector` HNSW distance (`<=>`), `ts_rank_cd`, `DISTINCT ON`, `FILTER`, and window functions read cleanly and predictably in explicit parameterized SQL without fighting ORM subquery abstractions.
- Both layers run inside the same `set_config('app.tenant_id', ...)` transaction, so Postgres RLS enforces tenant isolation uniformly.
