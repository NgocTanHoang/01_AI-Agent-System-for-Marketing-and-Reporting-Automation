# Test & Evaluation Strategy — AI Marketing Intelligence Platform

**Document Type:** Testing, Verification & Evaluation Strategy (Stage B — Revised)  
**Default Test Runtime:** Local `venv\` (`pytest`), Mock Mode (`ENABLE_MOCK_LLM=true`, `DDGS_ENABLED=false`), isolated `tmp_path` fixtures.

---

## 1. Testing Principles & Guardrails

1. **Zero Data Mutation:** All tests must use `tmp_path` for SQLite DBs, `memory.db`, `processed_dir`, and `chromadb` (with `SimpleHashEmbeddingFunction`). Never mutate `data/raw/`, `data/memory.db`, `data/chromadb/`, or `.env`.
2. **Mock-to-Live Parity:** `MockLLMProvider` must implement the exact same `BaseLLMProvider` interface and Pydantic output schemas as `OpenAICompatibleProvider`.
3. **No Test Cheating:** Never weaken assertions, delete failing tests, or mock away core business logic in integration tests.
4. **No Unsolicited Live API Calls:** Live provider tests only verify config, key presence, and error handling unless explicitly authorized by the user.
5. **Honest Reporting:** Skipped checks (Docker, Playwright browser binaries) and blocked checks (Live LLM calls) are explicitly marked `SKIPPED` or `BLOCKED`.

---

## 2. Test Pyramid & Directory Structure

- **Unit Tests (`tests/unit/` or `tests/test_*.py`):** LLM Gateway, Routing, Structured Output, Prompt Registry, Tool Registry, Marketing Domain Intelligence Layer (7 module contracts), Metrics, SQL Guardrails, BM25/RRF.
- **Integration Tests:** FastAPI + `CorePipelineService` + `MockLLMProvider` + SQLite + ChromaDB + SSE + State Recovery.
- **Evaluation Tests (`tests/evaluation/`, Phases 2 & 4):** Retrieval benchmarks + `domain_evaluation` suite (metric/formula selection, calculation accuracy, framework selection, unsupported benchmark detection, missing-data handling, hallucination detection).
- **E2E Local Verification:** Live `uvicorn` + `vite` dev server + SSE streaming + restart recovery.

---

## 3. Phase-by-Phase Test Plans

### Phase 1 — LLM Engineering & Domain Intelligence Foundations
- **LLM Gateway Unit Tests:**
  - Error classification: `401/403` → `AuthenticationError` (`is_retryable=False`); `429` → `RateLimitError` (`is_retryable=True`); `Timeout` → `TimeoutError` (`is_retryable=True`); `400` → `InvalidRequestError` (`is_retryable=False`).
  - Retry & Backoff: Retryable errors retry up to `max_retries` with backoff+jitter; non-retryable errors fail fast in 1 attempt and fall back.
  - Provider Switching & Routing: Task routing selects configured provider/model; OpenRouter fallback works when NVIDIA/Groq keys are absent.
  - Mock Mode Parity: `MockLLMProvider` satisfies `generate()`, `generate_structured()`, and `health_check()`.
- **Structured Output Unit Tests:**
  - Valid JSON passes Pydantic v2 validation and enforces separation of `verified_observations`, `calculated_metrics`, `framework_interpretation`, `assumptions`, `missing_information`, and `recommendations`.
  - Malformed JSON triggers bounded repair (max 1–2 attempts); exhausted repair falls back to deterministic structured schema (`error_type="invalid_structured_output"`).
- **Prompt Registry Unit Tests:**
  - Loads YAML templates from `config/prompts/`, validates domain/framework instruction references, renders variables cleanly, and errors on missing placeholders.
- **Tool Registry Unit Tests:**
  - Registers deterministic calculation tools (`compute_metrics`, `evaluate_formula`) and data tools; rejects invalid input schema, enforces `ToolPermission` boundaries, enforces per-tool timeout, and returns normalized `ToolExecutionResult`.
- **Marketing Domain Intelligence Layer Unit Tests (`tests/unit/test_marketing_knowledge.py`):**
  - Validates contracts for all 7 logical modules (`marketing_knowledge`, `framework_registry`, `formula_registry`, `metrics_registry`, `decision_rules`, `benchmark_registry`, `domain_evaluation`).
  - Validates `DataAvailabilityStatus` (`SUPPORTED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`, `REQUIRES_EXTERNAL_DATA`) alignment with actual audited SQLite columns: `revenue`/`units_sold`/`asp` = `SUPPORTED`; `roas_proxy`/`revenue_minus_budget_proxy`/`revenue_to_budget_return_proxy`/`budget_per_conversion`/`conversion_to_reach_ratio` = `PARTIALLY_SUPPORTED`; `aov`/`true_profit`/`true_roi`/`actual_cpa`/`ctr`/`cpc`/`clv` = `UNSUPPORTED`; `pestel` = `REQUIRES_EXTERNAL_DATA`.
  - Validates 5-way `KnowledgeOriginCategory` classification (`ESTABLISHED_DOMAIN_KNOWLEDGE`, `FORMULA_DEFINITION`, `INTERNAL_SYNTHETIC_DATASET`, `CONTEXT_DEPENDENT_DECISION_RULE`, `UNVERIFIED_OR_LLM_GENERATED`) and ensures synthetic dataset items cannot be labeled `VERIFIED_AUTHORITATIVE`.
  - Rejects unsourced/fabricated benchmarks in `benchmark_registry`.
  - Enforces `LLM_GENERATED` quarantine: cannot be marked `verification_status="verified"` or `reliability_level="VERIFIED_AUTHORITATIVE"`.
  - Loads all `config/knowledge/*.yaml` foundational seeds cleanly and verifies `FormulaKnowledge.deterministic_metric_key` matches `MetricsTool.compute()`.
- **Regression Gate:** `compileall`, full `pytest` (70 existing + new Phase 1 tests), `npm run lint`, `npm run build`, local Mock E2E.

### Phase 2 — Advanced RAG Engineering
- Ingestion unit tests (`.txt`, `.md`, `.csv`, `.xlsx`, `.docx`, empty/corrupt/unsupported files, duplicate & delete lifecycle).
- Hybrid retrieval tests comparing Dense-only vs BM25 + Dense (RRF) on `tmp_path` fixtures with `domain`/`knowledge_type`/`reliability_level` filters.
- Citation accuracy & abstention tests (returns insufficient-evidence notice when retrieval score < threshold; zero fabricated citations).
- RAG benchmark evaluation on 50–100 curated Q&A pairs (`Precision@K`, `Recall@K`, `MRR`, `NDCG@K`).

### Phase 3 — Domain-Aware Agentic Workflow
- Planner DAG tests: bounded tasks/depth, dependency ordering, domain-aware selective framework selection, and anti-mechanical check (simple KPI lookup does NOT force SWOT/STP/Porter).
- Executor & Checkpoint tests: parallel safe nodes, sequential dependent nodes, `PARTIAL_SUCCESS` on non-critical failure, `CANCELLED` handling, resume/recovery from checkpoint.
- `ResultValidator` tests: verifies prerequisite checks (flags missing `clicks`/`impressions`/`cogs`/`customer_id`), epistemic separation, and HITL approval gates.

### Phase 4 — Evaluation & Observability (`domain_evaluation`)
- Baseline evaluation runner on `benchmarks/datasets/` measuring all 8 required dimensions:
  1. **Metric & Formula Selection Accuracy**
  2. **Calculation Accuracy** (deterministic vs expected fixture outputs)
  3. **Appropriate Framework Selection** (precision & penalty for irrelevant/mechanical usage)
  4. **Evidence Grounding**
  5. **Unsupported Benchmark Detection** (flags unsourced/fabricated benchmark claims)
  6. **Missing-Data Handling** (`CTR`, `CPC`, `Gross Margin`, `CLV`/cohorts flagged rather than estimated)
  7. **Recommendation Relevance**
  8. **Hallucination & Unsupported Conclusions Detection**
- Tracing tests verifying `request_id`, `run_id`, `prompt_version`, `knowledge_ids_used`, latency, tokens, and secret redaction in `logs/traces.jsonl`.

### Phase 5 — Production Readiness
- Security & Governance tests: API key auth (when enabled), rate limit 429 response, SQL injection suite, `LLM_GENERATED` quarantine & staleness checks, and prompt-injection payloads embedded in user queries & ingested documents.

---

## 4. Release / Phase Acceptance Gates

Before concluding any Phase, ALL of the following must pass:
1. `.\venv\Scripts\python.exe -m compileall -q app.py main.py src tests` → exit `0`.
2. `.\venv\Scripts\python.exe -m pytest -v` → 0 failures, no weakened assertions.
3. `cd frontend && npm run lint` → 0 errors.
4. `cd frontend && npm run build` → exit `0`.
5. Local Mock Mode E2E check → `PASS`.
6. Protected local data (`data/raw/`, `data/memory.db`, `data/chromadb/`, `.env`) verified intact.
