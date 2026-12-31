# Real-data results (public documents)

- Documents: **47** (cord: 15, invoice: 7, sroie: 25)
- Model: `gemini-3.5-flash-lite`
- Sources: CORD v2 (CC BY 4.0), SROIE 2019, RVL-CDIP invoices labelled by hand.
- Small sample, so every percentage has a wide margin of error.

## Field accuracy (only fields that have a label)

| Field | Correct | Notes |
|---|---|---|
| vendor | 84.4% (27/32) | SROIE and hand-labelled invoices (CORD has no store names) |
| date | 62.1% (18/29) | SROIE and hand-labelled invoices (CORD has no dates) |
| total | 63.8% (30/47) | all sources |
| currency | 100.0% (5/5) |  |
| invoice_number | 33.3% (2/6) |  |

## Routing (the number that matters in real use)

- Every labelled field right: 44.7% (21/47)
- Auto-approved: 2.1% (1/47)
- **Auto-approved but wrong: 0.0% (0/1)**
- Sent to review: 97.9% (46/47)
- Crashed: 0

## Speed and cost

- Latency p50 47.9s, p95 49.7s (includes free-tier throttling, so it is not production latency)
- Total cost: $0.2399

## Limits

- CORD receipts are Indonesian and carry no currency symbol, so the currency check sends many to review by design.
- Thousands separators ('60.000') are a known trap; wrong totals there are real findings.
- Single run, one model, small sample: treat as indicative, not as a benchmark.
