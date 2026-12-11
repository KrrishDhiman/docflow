# ADR 005 (E5): Hybrid Search (Vector vs FTS vs RRF vs Cross-Signal Reranker)

- **Status:** Accepted (`hybrid_rerank` default for Search & Ask)
- **Date:** 2026-12-11

## Benchmark (`evals/run_eval.py`, 17 RAG queries across 35 documents in Postgres + pgvector)
| Mode | Recall@5 | MRR |
|---|---:|---:|
| `vector` only (`pgvector` HNSW cosine) | 0.765 | 0.499 |
| `fts` only (Postgres `tsvector` GIN) | 0.235 | 0.102 |
| `hybrid` (RRF `k=60`) | 0.647 | 0.233 |
| `hybrid_rerank` (RRF + exact-code/lexical reranker) | **0.941** | **0.941** |

## Why SQL Routing Remains Essential
On numeric aggregation questions across multi-invoice vendors:
- **With SQL router (`sql_query_extractions`):** **96.88%** answer accuracy (100.0% route accuracy).
- **Without SQL router (forced `vector_search`):** **33.33%** answer accuracy.

## Decision
Use **`hybrid_rerank`** for semantic & invoice-code retrieval (`INV-2043`), and route aggregation/count/spend questions to **read-only SQL** inside the tenant's RLS-enforced transaction.
