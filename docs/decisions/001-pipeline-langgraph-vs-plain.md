# ADR 001 (E1): LangGraph Checkpointed Pipeline vs Plain Extraction Function

- **Status:** Accepted (LangGraph + `PostgresSaver` for async worker; plain function preserved for fast unit baselines)
- **Date:** 2026-12-11

## Benchmark (`bench/run_all.py` + `evals/run_eval.py`)
| Approach | Code Size | p50 Orchestration Time | Resume After Mid-Job Crash | Repeated `extract` Calls (20 Jobs) |
|---|---:|---:|---|---|
| Plain function (`extract_invoice_plain`) | 222 lines | 8.764 ms | Restarts from step 0 | Re-runs full pipeline |
| LangGraph + `PostgresSaver` (`thread_id=document_id`) | 559 lines | 52.903 ms | Resumes from `validate` checkpoint | **0** repeated `extract` calls (`20/20` completed) |

## Decision
Use **LangGraph** with `PostgresSaver` (`thread_id = str(document_id)`) inside the Celery worker for production document processing, while retaining `extract_invoice_plain` behind the shared extractor interface for unit tests and fast ablations.

## Trade-offs
LangGraph adds ~44 ms of orchestration overhead per document and ~337 additional lines of state-graph wiring, which is negligible compared to LLM/OCR latency (~300 ms to several seconds) while saving paid LLM calls on worker restarts or `SIGKILL` crashes.
