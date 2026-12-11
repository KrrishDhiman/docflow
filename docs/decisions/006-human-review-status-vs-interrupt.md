# ADR 006 (E6): Human Review Workflow (`needs_review` Status vs LangGraph Interrupt)

- **Status:** Accepted (`needs_review` state persisted in Postgres)
- **Date:** 2026-12-11

## Context
Human review in accounts payable often happens hours or days after extraction, across multiple reviewers, with edits logged per field for future eval datasets.

## Decision
Complete the async worker pipeline by persisting `status = "needs_review"` (or `"approved"` when confidence >= `0.85` and zero validation errors) and handling human edits/approvals via REST endpoints (`PATCH /extractions/{id}`, `POST /extractions/{id}/approve`, `POST /extractions/{id}/reject`) instead of holding open a suspended `LangGraph interrupt()` checkpoint waiting on human input.

## Rationale
- Avoids tying long-lived human review sessions to LangGraph state schema versions across deployments.
- Keeps every correction queryable in SQL (`field_corrections`) for accuracy analytics (`GET /analytics/accuracy`) and downstream webhook triggers.
