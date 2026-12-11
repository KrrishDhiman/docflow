# ADR 008 (E8): Live UI Updates (Polling vs Server-Sent Events)

- **Status:** Accepted (SSE for streaming Ask & single-doc status; smart conditional polling on list view)
- **Date:** 2026-12-11

## Decision
- Use **Server-Sent Events (`POST /ask` & `GET /documents/{id}/events`)** for streaming LLM answers with citations and real-time single-document status transitions.
- Use **conditional TanStack Query polling (`refetchInterval: 2000ms` ONLY while any row is `uploaded` or `processing`)** on the `/documents` list table.

## Rationale
Conditional list polling consumes zero idle connections once jobs settle while keeping N-document table refreshes simple, whereas SSE provides immediate token streaming and citation rendering on `/ask`.
