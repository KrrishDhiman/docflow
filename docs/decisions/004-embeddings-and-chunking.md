# ADR 004 (E4): Chunk Size (300 vs 600 Tokens) & Embedding Provider

- **Status:** Accepted (`chunk_size_tokens=300`, `LocalHashEmbedder` / `OpenAIEmbedder` interface)
- **Date:** 2026-12-11

## Benchmark (`bench/run_all.py`, N=35 seeded invoices, `hybrid_rerank` vs `fts`)
| Chunk Size | `vector` Recall@5 | `fts` Recall@5 | `hybrid_rerank` Recall@5 | `hybrid_rerank` p50 Latency |
|---|---:|---:|---:|---:|
| 300 tokens (40 overlap) | 0.765 | **0.294** | 0.941 | 2.14 ms |
| 600 tokens (40 overlap) | 0.765 | 0.235 | 0.941 | 2.26 ms |

## Decision
Default to **300-token overlapping chunks** with `EmbeddingProviderProtocol` supporting local 384-d subword/token hashing (`local-hash-384`, zero network/GPU dependency) and OpenAI `text-embedding-3-small` (`dimensions=384`) in production.

## Rationale
300-token chunks slightly improve FTS recall (`0.294` vs `0.235`) and produce tighter bounding-box highlights for UI citations.
