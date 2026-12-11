# DocFlow Evaluation Results

> Generated automatically by `evals/run_eval.py` on 2026-12-11 09:01 UTC.
> Mode: `LLM_PROVIDER=demo` · OCR status: `Tesseract installed`.

## 1. Extraction Evaluation (130 Synthetic Documents)

| Split | Docs | Overall Field Acc | Document Exact Acc | Auto-Approved % | Auto-Approved Acc | p50 Latency (ms) | p95 Latency (ms) | Avg Cost (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `train_80` | 80 | 100.0% | 100.0% | 98.75% | 100.0% | 13.94 | 447.73 | $0.000000 |
| `test_20` | 20 | 100.0% | 100.0% | 100.0% | 100.0% | 17.86 | 419.0 | $0.000000 |
| `receipts_30` | 30 | 100.0% | 100.0% | 100.0% | 100.0% | 15.97 | 20.69 | $0.000000 |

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

## 2. Repair Loop Ablation (always the demo reader, with injected errors)

| Configuration | Measured Result |
|---|---:|
| Initial drift exact total match — without repair (N=20) | 0.0% |
| Initial drift exact total match — with re-read repair (N=20) | 100.0% |
| Printed mismatches preserved & routed to `needs_review` (N=10) | 100.0% |

## 3. Hybrid Search & Ask Agent (N=32 Questions in Postgres + pgvector)

| Search Mode | Recall@5 | MRR |
|---|---:|---:|
| `vector` | 0.765 | 0.499 |
| `fts` | 0.176 | 0.1 |
| `hybrid` | 0.647 | 0.233 |
| `hybrid_rerank` | 0.941 | 0.941 |

- **SQL vs Vector Routing Accuracy:** 100.0% (32 questions)
- **Answer Fact Match Accuracy (with SQL router):** 96.88%
- **Numeric Aggregation Accuracy WITHOUT SQL Router (vector-only):** 66.67%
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
