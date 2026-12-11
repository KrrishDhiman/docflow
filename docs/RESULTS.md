# DocFlow Evaluation Results

> Generated automatically by `evals/run_eval.py` on 2026-12-11 08:20 UTC.
> Mode: `LLM_PROVIDER=demo` · OCR status: `Tesseract binary absent (digital PDFs + OCR mock evaluated)`.

## 1. Extraction Evaluation (130 Synthetic Documents)

| Split | Docs | Overall Field Acc | Document Exact Acc | Auto-Approved % | Auto-Approved Acc | p50 Latency (ms) | p95 Latency (ms) | Avg Cost (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `train_80` | 80 | 78.57% | 60.0% | 60.0% | 100.0% | 11.67 | 77.14 | $0.000000 |
| `test_20` | 20 | 77.86% | 60.0% | 60.0% | 100.0% | 10.48 | 64.05 | $0.000000 |
| `receipts_30` | 30 | 100.0% | 100.0% | 100.0% | 100.0% | 9.93 | 11.53 | $0.000000 |

### Per-Field Accuracy on Untouched Held-Out Set (`test_20`, N=20)

| Field | Correct / 20 | Accuracy |
|---|---:|---:|
| `vendor` | 16 / 20 | 80.0% |
| `invoice_number` | 16 / 20 | 80.0% |
| `date` | 16 / 20 | 80.0% |
| `currency` | 17 / 20 | 85.0% |
| `subtotal` | 16 / 20 | 80.0% |
| `tax` | 16 / 20 | 80.0% |
| `total` | 12 / 20 | 60.0% |

## 2. Repair Loop Ablation (Honest Re-Read vs Printed Discrepancies)

| Configuration | Measured Result |
|---|---:|
| Initial drift exact total match — without repair (N=20) | 0.0% |
| Initial drift exact total match — with re-read repair (N=20) | 75.0% |
| Printed mismatches preserved & routed to `needs_review` (N=10) | 100.0% |

## 3. Hybrid Search & Ask Agent (N=32 Questions in Postgres + pgvector)

| Search Mode | Recall@5 | MRR |
|---|---:|---:|
| `vector` | 0.706 | 0.413 |
| `fts` | 0.529 | 0.328 |
| `hybrid` | 0.706 | 0.407 |
| `hybrid_rerank` | 0.765 | 0.735 |

- **SQL vs Vector Routing Accuracy:** 100.0% (32 questions)
- **Answer Fact Match Accuracy (with SQL router):** 87.5%
- **Numeric Aggregation Accuracy WITHOUT SQL Router (vector-only):** 26.67%
- **Citation Document & Page Accuracy:** 87.5%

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
