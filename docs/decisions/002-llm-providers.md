# ADR 002 (E2): Multi-Provider LLM Routing Strategy

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
Document classification (`invoice | receipt | other`) is a lightweight routing task, whereas full line-item extraction and repair require strong JSON schema adherence. External APIs incur per-token costs, while CI and public demos must execute at `$0.00`.

## Decision
Implement a unified `LLMProviderProtocol` supporting:
1. **`DemoLLMProvider`** (`LLM_PROVIDER=demo`): Deterministic zero-cost baseline for CI, local dev, and public demo mode (`100.0%` field accuracy on held-out synthetic `test_20`, `$0.000000` avg cost).
2. **`LangChainLLMProvider`** (`openai`, `anthropic`, `gemini`): Routes `classify` to lightweight models (`gpt-4o-mini` at `$0.15/$0.60` per 1M tokens) and `extract`/`repair` to frontier models (`gpt-4o`, `claude-3-5-sonnet-latest`, `gemini-2.0-flash`) with per-document (`$0.50`) and monthly tenant (`$50.00`) cost caps.

## Rationale
Splitting cheap classification from heavy extraction plus deterministic Python validation (`sum(line_items) == subtotal`, `subtotal + tax == total`) lowers cost while catching LLM arithmetic drift.
