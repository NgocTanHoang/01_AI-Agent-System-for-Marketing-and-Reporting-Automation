# Implementation Roadmap — AI Marketing Intelligence Platform

**Document Type:** Engineering Roadmap & Gap Analysis (Stage B — Revised)  
**Strategic Direction:** General Marketing Intelligence Platform (combining marketing domain knowledge, deterministic analytics, established frameworks, evidence-grounded LLM reasoning, specialized agents/tools, and reproducible evaluation).  
**Baseline Verified:** 2026-12-03 (Phase 0 — 70/70 `pytest` PASS, `compileall` PASS, `eslint` PASS, `vite build` PASS, Local Mock E2E PASS)  
**Environment Constraints:** Local `venv\` (Python 3.11.9), Node v22.14.0, NO Docker/Compose, NO unnecessary package installs, protect `data/` and `.env`.

---

## 1. Phase 0 & Data Availability Baseline

- **Codebase & Tests Verified:** `compileall` (exit 0), `pytest` (**70/70 PASS**), `eslint` (0 errors), `vite build` (3.88s), Local Mock E2E (PASS).
- **SQLite Schema Audit (`data/raw/marketing_intelligence.db`):**
  - Audited all 5 tables (`sales` 35,876 rows, `marketing_campaigns` 50, `sales_performance` 375, `social_sentiment` 1,000, `competitor_products` 8).
  - Verified `SUPPORTED` (`revenue`, `units_sold`, **ASP** `revenue/units_sold`, Monthly Revenue, Channel/Region/Age breakdowns, `budget`, `reach`, `conversions`), `PARTIALLY_SUPPORTED` (`attributed_revenue_to_budget_ratio` / ROAS proxy, `revenue_minus_budget_proxy`, `revenue_to_budget_return_proxy` / ROI proxy, `budget_per_conversion`, `conversion_to_reach_ratio` = `conversions / reach`, Funnel/STP/SWOT/4P/BCG), `UNSUPPORTED` (**AOV** due to missing `order_id`, Verified Profit/ROI due to missing COGS, Actual Spend/CPA, `CTR`, `CPC`, `CPM`, `CLV`/Cohorts, Multi-Touch Attribution, Sentiment time-series), and `REQUIRES_EXTERNAL_DATA` (`PESTEL`, `Porter's Five Forces`, external benchmarks, market share).
  - Noted minor config drift: `sales.region` has 5 regions (`Mekong Delta` included) while `config/pipeline.json` lists 4 regions.

---

## 2. Gap Analysis Matrix

| Area | Đã có & hoạt động (Keep) | Đã có nhưng cần cải tiến (Upgrade) | Chưa có (Build New) | Chưa xác minh (Blocked/Skipped) |
|---|---|---|---|---|
| **API & Streaming** | FastAPI REST + SSE (`/api/health`, `/api/run-pipeline`, `/api/stream/*`, legacy routes) | OpenAPI error schemas, optional auth/rate-limit middleware | API auth/RBAC, per-IP rate limiting (Phase 5) | Production load / multi-worker concurrency |
| **LLM Integration** | `ModelRouterTool`, `_RateLimiter`, Mock Mode | Split-brain config (`config.py` vs `MODEL_TIERS`), OpenRouter missing from chain, no typed error retry/backoff | `BaseLLMProvider` (`OpenAICompatibleProvider`, `MockLLMProvider`), unified task routing | Live NVIDIA NIM / Groq / OpenRouter quality & latency |
| **Structured Output** | Pydantic schemas for API/Dashboard/KPI (`schemas.py`) | Agent outputs are raw markdown strings | 6 Pydantic v2 agent schemas separating verified observations, calculated metrics, framework interpretation, assumptions, missing info, recommendations + repair loop | Live model JSON-mode adherence |
| **Prompt & Tooling** | `EnterpriseDataTools`, `DDGSSearchTool`, `MetricsTool` | Prompts hardcoded in `agents.py` / `router_agent.py`; no unified tool registry | Versioned `PromptRegistry` (`config/prompts/`) with domain/framework refs; `ToolRegistry` registering deterministic calculation tools | — |
| **Marketing Domain Intelligence Layer** | `MetricsTool` deterministic KPIs, 9 brand `.txt` files | No 7-module domain layer, no `DataAvailabilityStatus`, no framework/formula/decision-rule contracts | `src/core/knowledge/` (`marketing_knowledge`, `framework_registry`, `formula_registry`, `metrics_registry`, `decision_rules`, `benchmark_registry`, `domain_evaluation`) + `config/knowledge/` seeds | Automated framework selection precision (Phase 4) |
| **RAG & Knowledge** | `BrandKnowledgeDB` (ChromaDB + fallback hash) | Dense-only, `.txt`/`.md` only, no lifecycle CRUD | Multi-format ingestion, Pure-Python BM25 + Dense + RRF hybrid retrieval, citations, abstention, 50–100 Q benchmark | Cross-encoder reranker gain (Phase 2) |
| **Agent Workflow** | Fast-track vs 5 parallel + synthesizer, SQL self-correction, `PipelineStateManager` | Hardcoded 2-branch flow, no Planner/DAG/Validator | Domain-aware `Planner` (bounded DAG), `WorkflowExecutor` + checkpoints, `ResultValidator`, `PARTIAL_SUCCESS`/`CANCELLED`, HITL gates | — |
| **Eval & Observability** | `agent_logs`, `memory.db`, SSE telemetry | No `trace_id`, no eval datasets/baselines | `domain_evaluation` + RAG/routing/SQL eval suites (`benchmarks/datasets/`), JSONL/OTel tracing + secret redaction | External OTLP/Langfuse export |
| **Frontend** | React 19 + Vite 8 + Chart.js 4 | `docs/architecture.md` stale `obsidian` naming | Additive UI surfaces for citations, framework rationale, missing-data caveats, eval metrics | Playwright live browser E2E |

---

## 3. Phased Roadmap (Phases 1–5)

```text
Phase 0 (Verified) ──▶ Phase 1 (Foundations: 83/83 pytest PASS)
                            │
                            ▼
                       Phase 1.5 / Phase 2 Milestone 0 (Integration Closure Gate)
                            │
                            ▼
                       Phase 2 (Advanced RAG: Ingestion, Pure-Python BM25+RRF, Citations, Knowledge Lifecycle)
                            │
                            ▼
                       Phase 3 (Domain-Aware Agentic Workflow: Planner DAG, Checkpoints, ResultValidator, HITL)
                            │
                            ▼
                       Phase 4 (Evaluation & Observability: Domain/RAG/Agent Benchmarks + Request Tracing)
                            │
                            ▼
                       Phase 5 (Production Readiness: Security, Governance, Prompt-Injection Defense, Docs)
```

| Phase | Marketing Domain Intelligence Layer Scope | Core Platform Deliverables |
|---|---|---|
| **Phase 1 (Foundations — Audited)** | Architecture, interfaces & Pydantic v2 contracts for all 7 logical modules (`marketing_knowledge`, `framework_registry`, `formula_registry`, `metrics_registry` with `DataAvailabilityStatus`, `decision_rules`, `benchmark_registry`, `domain_evaluation` stub) + minimal verified seed definitions (`config/knowledge/`) aligned to audited SQLite schema | `LLMGateway` (`src/core/llm/`), 6 agent structured output schemas (`src/core/schemas_agents.py`), `PromptRegistry` (`config/prompts/`), `ToolRegistry` (`src/core/tool_registry.py`), `MetricsTool` deterministic proxies |
| **Phase 1.5 / M0 (Integration Closure — Completed)** | Wired `MarketingDomainIntelligenceLayer` runtime lookup (`classify_query_domain`, `build_runtime_domain_context`) into `CorePipelineService` and `MarketingAgents`; unified `MetricsTool` with `config/knowledge/metrics.yaml` | Wired `ToolRegistry` runtime dispatch, completed `PromptRegistry` migration (`router.yaml` + `document_artifact_composer`), persisted `structured_data` + telemetry with redaction, aligned proxy labels (`docs/PHASE_2_MILESTONE_0_REPORT.md`) |
| **Phase 2 (RAG & Lifecycle — M0–M4 Closed & Approved)** | M1 ingestion (`docs/PHASE_2_MILESTONE_1_REPORT.md`), M2 Pure-Python BM25 + RRF + 11-type `SpecializedKnowledgeRouter` (`docs/PHASE_2_MILESTONE_2_REPORT.md`), M3 Citations + 7-state Abstention + 8-state Lifecycle + Dense/BM25 Index Sync (`docs/PHASE_2_MILESTONE_3_CLOSURE_AUDIT_V3.md`: **`APPROVED_TO_CLOSE_M3`**, `145/145 pytest PASS`), and M4 74-query bilingual benchmark & evidence-driven optimization (`docs/PHASE_2_MILESTONE_4_BASELINE_REPORT.md`, `docs/PHASE_2_MILESTONE_4_REPORT.md`) | `src/rag/*`, `benchmarks/rag/*` (**`154/154 pytest PASS`**, `rag_v2_enabled=False` preserving legacy `brand_knowledge = 43`; **Phase 2 M0–M4 Closed & Approved 2026-12-03**) |
| **Phase 3 (Agentic Workflow)** | Domain-aware 8-step application protocol: objective → domain → selective framework/formula → prerequisite & `DataAvailabilityStatus` check → deterministic calculation → `ResultValidator` anti-mechanical & epistemic check | `src/workflows/*` (bounded DAG `Planner`, `WorkflowExecutor`, checkpoints, `PARTIAL_SUCCESS`/`CANCELLED`, HITL gates) |
| **Phase 4 (Evaluation & Obs)** | `domain_evaluation` measuring metric/formula selection, calculation accuracy, framework selection, evidence grounding, unsupported benchmark detection, missing-data handling, recommendation relevance, and hallucination | `src/evaluation/*`, `src/observability/*` (local JSONL/OTel `trace_id`, `knowledge_ids_used`, secret redaction), `benchmarks/datasets/` |
| **Phase 5 (Production)** | Knowledge governance (`LLM_GENERATED` quarantine enforcement, `last_verified_at` staleness alerts), prompt-injection sanitization on ingested knowledge | Optional API auth, rate limiting, security test suite, OpenAPI & local deployment docs |

---

## 4. Phase 1 Closure Audit Status & Phase 2 Pre-Implementation Gate

- **Phase 1 Closure Audit (`docs/PHASE_1_CLOSURE_AUDIT.md`, audited 2026-12-03):**
  - **Regression Tests:** `.\venv\Scripts\python.exe -m pytest -q` → **`83 passed, 16 warnings in 54.40s`**.
  - **Runtime Integration Tally:** **5 `IMPLEMENTED_AND_INTEGRATED`**, **3 `PARTIALLY_IMPLEMENTED`** (`PromptRegistry` in router/relaxation/artifact composer, `structured_data` persistence in `CorePipelineService`, metric label/source-of-truth consistency), **2 `IMPLEMENTED_BUT_NOT_INTEGRATED`** (`ToolRegistry`, `MarketingDomainIntelligenceLayer`).
  - **Next Gate:** Milestone 0 (Integration Closure) **COMPLETED** (`88/88 pytest PASS`, `eslint` 0 errors, `vite build` PASS — see `docs/PHASE_2_MILESTONE_0_REPORT.md`). Ready to begin Phase 2 Milestone 1 upon approval, following `docs/PHASE_2_TECHNICAL_DESIGN.md` and `docs/PHASE_2_TEST_STRATEGY.md`.

### Phase 1 Deliverables (Audited)
1. **LLM Gateway (`src/core/llm/` + `src/core/llm.py` facade):** `BaseLLMProvider` (`OpenAICompatibleProvider`, `MockLLMProvider`), unified task-based routing (restoring OpenRouter fallback), typed `ProviderError` hierarchy, exponential backoff + jitter on retryable errors only, token/latency tracking.
2. **Structured Agent Output (`src/core/schemas_agents.py`):** 6 Pydantic v2 schemas explicitly separating `verified_observations`, `calculated_metrics`, `applied_frameworks` (optional + `framework_applicability_rationale`), `framework_interpretation`, `assumptions`, `missing_information`, and `recommendations` + `.to_markdown()` + bounded repair loop (max 1–2 retries) + structured fallback.
3. **Prompt Registry (`src/core/prompts/` + `config/prompts/*.yaml`):** Versioned templates referencing domain knowledge IDs and conditional framework-selection instructions; removes hardcoded campaign names.
4. **Tool Registry (`src/core/tool_registry.py`):** Unified registry with input/output schemas, `ToolPermission`, timeout guards, registering deterministic calculation tools (`compute_metrics`, `evaluate_formula`) alongside `sql_query`, `vector_search`, `web_search`, `export_report`.
5. **Marketing Domain Intelligence Layer Foundations (`src/core/knowledge/` + `config/knowledge/`):** Interfaces and Pydantic v2 contracts for all 7 logical modules, `DataAvailabilityStatus` (`SUPPORTED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`, `REQUIRES_EXTERNAL_DATA`), `KnowledgeOriginCategory` (5-way seed provenance classification), `LLM_GENERATED` quarantine validator, and minimal verified seeds (`asp`, `aov`, `roas_proxy`, `revenue_minus_budget_proxy`, `revenue_to_budget_return_proxy`, `budget_per_conversion`, `conversion_to_reach_ratio`, `ctr`/`cpc` missing-data rules, `SWOT`, `STP`, budget caution rule, synthetic dataset scope).
6. **Unit & Regression Tests:** Full unit tests for all Phase 1 modules + re-run of all 70 existing pytest tests, `eslint`, `vite build`, and local Mock E2E.

### Phase 1 Acceptance Criteria
1. Agents do not depend directly on `OpenAI(...)` or hardcoded provider URLs.
2. Providers and task models are configurable via `config/pipeline.json` + env vars without code edits.
3. All 6 agent outputs validate against Pydantic v2 schemas separating verified observations, calculated metrics, framework interpretation, assumptions, missing info, and recommendations, with bounded repair + structured fallback.
4. Retry logic uses bounded exponential backoff + jitter only on retryable errors; fail-fast on auth/invalid-request.
5. `LLMResponse` records `prompt_version`, `attempts`, `error_type`, `latency_ms`, and token usage.
6. Prompts load from versioned `config/prompts/*.yaml` via `PromptRegistry` and can reference domain knowledge/framework rules.
7. `ToolRegistry` registers deterministic calculation tools (`compute_metrics`, `evaluate_formula`) and data/search tools with schemas, permissions, and timeouts.
8. `src/core/knowledge/` defines the 7 logical module interfaces/contracts, `DataAvailabilityStatus` aligned with the audited SQLite schema, `LLM_GENERATED` quarantine enforcement, and validated foundational seeds in `config/knowledge/`.
9. Mock Mode (`ENABLE_MOCK_LLM=true`) passes all unit, integration, and E2E tests without API keys.
10. Zero regressions on all 70 existing pytest tests, `eslint`, `vite build`, and REST/SSE API contracts.

---

## 5. Summary of Changes vs Original Design

1. **Strategic Repositioning:** Shifted from general/digital analytics framing to an explicit **General Marketing Intelligence Platform** with a first-class **Marketing Domain Intelligence Layer**.
2. **7 Logical Modules Added:** Structured `src/core/knowledge/` around `marketing_knowledge`, `framework_registry`, `formula_registry`, `metrics_registry`, `decision_rules`, `benchmark_registry`, and `domain_evaluation`.
3. **Empirical Data Availability Audit Added:** Audited the actual `marketing_intelligence.db` schema (5 tables) and classified every metric/framework as `SUPPORTED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`, or `REQUIRES_EXTERNAL_DATA` (catching missing `clicks`/`impressions`/`cogs`/`customer_id`/`order_id` and the 4-vs-5 region discrepancy).
4. **Epistemic Separation in Structured Schemas:** Extended agent output schemas so every recommendation separates verified observations, calculated metrics, framework interpretation (+ applicability rationale), assumptions, and missing data.
5. **Expanded Phase 4 Evaluation:** Added explicit `domain_evaluation` criteria (metric/formula selection, calculation accuracy, framework selection, unsupported benchmark detection, missing-data handling, hallucination detection).

---

## 6. Phase 2 Progress Status (Updated 2026-12-03)
- **Milestone 0 (Integration Closure):** Completed (`88/88 pytest PASS`).
- **Milestone 1 (Multi-Format Ingestion & Processing Pipeline):** Completed (`98/98 pytest PASS`).
- **Milestone 2 (BM25, Hybrid RRF & Specialized Retrieval):** Completed (`118/118 pytest PASS`).
- **Milestone 3 (Citations, Abstention & Knowledge Lifecycle):** Closed & Approved via Closure Audit V3 (`145/145 pytest PASS`).
- **Milestone 4 (RAG Evaluation & Retrieval Benchmark):** **Closed & Approved (2026-12-03)** (`154/154 pytest PASS`; 74-query frozen benchmark, Baseline v0 + Post-Opt v1, `rag_v2_enabled=False` preserved) — see [PHASE_2_MILESTONE_4_BASELINE_REPORT.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_2_MILESTONE_4_BASELINE_REPORT.md) and [PHASE_2_MILESTONE_4_REPORT.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_2_MILESTONE_4_REPORT.md). **Phase 2 (M0–M4) is 100% closed**.
- **Phase 3 — Milestone 6 (RAG v2 Production Integration & E2E Pipeline):** **Closed & Approved (2026-12-03)** (`164/164 pytest PASS`, `rag_v2_enabled=False` preserved on production) — see [PHASE_3_MILESTONE_6_INTEGRATION_DESIGN.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_3_MILESTONE_6_INTEGRATION_DESIGN.md) and [PHASE_3_MILESTONE_6_REPORT.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_3_MILESTONE_6_REPORT.md).
- **Phase 3 — Milestone 7 & Core Milestone 8 (Web Application Build & Operational Hardening):** **Closed & Approved (2026-12-03)** (`167/167 pytest PASS`, `rag_v2_enabled=False` preserved) — see [PHASE_3_MILESTONE_7_8_REPORT.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_3_MILESTONE_7_8_REPORT.md).
- **Phase 4 — Milestone 9 (Security, Reliability, Observability, Performance & UAT):** **Closed & Approved (2026-12-03)** (`198/198 pytest PASS`, `14/14 UAT PASS`, `PRODUCTION_DATA_INTEGRITY=PASS`) — see [PHASE_4_MILESTONE_9_REPORT.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_4_MILESTONE_9_REPORT.md).
- **Phase 4 — Milestone 10 & Milestone 11 (Release Engineering, Documentation & Final Acceptance `v1.0.0`):** **COMPLETED (2026-12-03)** (`203/203 pytest PASS`, `compileall` PASS, `eslint` 0 errors, `vite build` PASS, `PRODUCTION_DATA_INTEGRITY=PASS`, `rag_v2_enabled=False` preserved) — see [FINAL_ACCEPTANCE_REPORT.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/FINAL_ACCEPTANCE_REPORT.md).
