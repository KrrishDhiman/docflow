# DocFlow Evaluation Results

> Generated automatically by `evals/run_eval.py` on 2026-12-11 06:35 UTC.
> Mode: `LLM_PROVIDER=demo` · OCR status: `Tesseract installed`.

## 1. Extraction Evaluation (130 Synthetic Documents)

| Split | Docs | Overall Field Acc | Document Exact Acc | Auto-Approved % | Auto-Approved Acc | p50 Latency (ms) | p95 Latency (ms) | Avg Cost (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `train_80` | 80 | 99.64% | 98.75% | 100.0% | 98.75% | 41.24 | 306.85 | $0.000000 |
| `test_20` | 20 | 100.0% | 100.0% | 100.0% | 100.0% | 35.49 | 309.49 | $0.000000 |
| `receipts_30` | 30 | 100.0% | 100.0% | 100.0% | 100.0% | 20.21 | 71.68 | $0.000000 |

### Per-Field Accuracy on Untouched Held-Out Set (`test_20`, N=20)

| Field | Correct / 20 | Accuracy |
|---|---:|---:|
| `vendor` | 20 / 20 | 100.0% |
| `invoice_number` | 20 / 20 | 100.0% |
| `date` | 20 / 20 | 100.0% |
| `currency` | 20 / 20 | 100.0% |
| `subtotal` | 20 / 20 | 100.0% |
| `tax` | 20 / 20 | 100.0% |
| `total` | 20 / 20 | 100.0% |

## 2. Repair Loop Ablation (Injected Arithmetic Drift, N=20)

| Configuration | Total Field Accuracy |
|---|---:|
| Without repair loop | 0.0% |
| With deterministic validator + repair loop (max 2 tries) | 100.0% |

## 3. Hybrid Search & Ask Agent (N=32 Questions in Postgres + pgvector)

| Search Mode | Recall@5 | MRR |
|---|---:|---:|
| `vector` | 0.765 | 0.499 |
| `fts` | 0.235 | 0.102 |
| `hybrid` | 0.647 | 0.233 |
| `hybrid_rerank` | 0.941 | 0.941 |

- **SQL vs Vector Routing Accuracy:** 100.0% (32 questions)
- **Answer Fact Match Accuracy (with SQL router):** 96.88%
- **Numeric Aggregation Accuracy WITHOUT SQL Router (vector-only):** 33.33%
- **Citation Document & Page Accuracy:** 96.88%

## 4. Crash Recovery & Webhook Idempotency (N=20 Jobs)

| Metric | Measured Result |
|---|---:|
| Jobs completed after mid-pipeline crash | 20 / 20 |
| Repeated `extract` LLM calls after crash | 0 |
| Duplicate webhook deliveries on retry/re-enqueue | 0 |

## Methodology & Honest Limitations

- **Synthetic dataset vs real scans:** 100 invoices + 30 receipts were generated with `Faker` + `reportlab`/`Pillow` across 6 layouts (including rotated/blurred bitmap PDFs). Real vendor scans exhibit greater layout variance, handwritten notes, and multi-page tables.
- **Held-out discipline:** `test_20` (20 invoices) was held out untouched from prompt/heuristic tuning.
- **Demo mode:** Default CI/eval runs use `DemoLLMProvider` ($0.00 cost) for deterministic reproducibility; plug `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GOOGLE_API_KEY` and `LLM_PROVIDER` to benchmark external frontier models.
- **OCR dependency:** On hosts without the `tesseract` binary installed (standard inside Docker worker image), scanned bitmap PDFs have empty text and correctly route to `needs_review` rather than silently auto-approving.
