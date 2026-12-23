# Phase 2 — Milestone 0 Report: Integration Closure (M0.1–M0.5)

**Report Date:** 2026-12-03  
**Milestone:** Phase 2 — Milestone 0 (Integration Closure)  
**Environment:** Local `venv\` (`Python 3.11.9`, `pytest 9.0.3`), Node `v22.14.0`, `ENABLE_MOCK_LLM=true`, `DDGS_ENABLED=false`, NO Docker/Compose, zero live LLM API calls.  
**Data Integrity:** `.env`, `data/raw/`, `data/chromadb/`, `data/memory.db`, and `data/processed/` were **not** modified or mutated by tests (all automated tests ran in isolated `tmp_path`).

---

## 1. Summary of Changes (M0.1–M0.5)

| Item | Scope Implemented | Primary Files Modified |
|---|---|---|
| **M0.1 — ToolRegistry Runtime Integration** | Wired `ToolRegistry` (`build_default_tool_registry`) into `CorePipelineService` and `MarketingRouterAgent`. Runtime execution now dispatches `compute_metrics`, `evaluate_formula` (`formula.asp`), `sql_query`, `vector_search`, `web_search`, and `export_report` via `ToolRegistry.execute(...)`, recording compact non-sensitive telemetry (`tool_executions`) in `route_trace`. | `src/core/tool_registry.py`, `src/core/router_agent.py`, `src/core/pipeline.py` |
| **M0.2 — Marketing Domain Intelligence Runtime Integration** | Added `classify_query_domain(...)` and `build_runtime_domain_context(...)` to `MarketingDomainIntelligenceLayer`. `CorePipelineService` injects domain classification, `DataAvailabilityStatus`, applicable `DecisionRuleKnowledge`, selective `FrameworkKnowledge` (anti-mechanical: omitted on simple KPI lookups), and benchmark guardrails into `routed_context` and `route_trace["domain_context"]`; `MarketingAgents` respects selected frameworks in structured fallbacks. | `src/core/knowledge/registry.py`, `src/core/pipeline.py`, `src/core/agents.py` |
| **M0.3 — PromptRegistry Completion** | Migrated remaining hardcoded prompts in `MarketingRouterAgent` (`decide_route` → `router_classify`, `generate_sql_query` → `sql_planner`, `_execute_sql_with_self_correction` → `sql_self_correction`), `CorePipelineService._relax_query()` (`query_relaxation`), and `build_document_artifact()` (`document_artifact_composer`) to `PromptRegistry`, propagating `prompt_version` to `LLMResponse` and `AgentStatus`. | `config/prompts/router.yaml`, `config/prompts/agents.yaml`, `src/core/router_agent.py`, `src/core/pipeline.py`, `src/core/utils/dashboard_builder.py` |
| **M0.4 — Structured Output Persistence** | Added optional additive fields (`structured_data`, `prompt_version`, `attempts`, `error_type`) to `AgentStatus` (`src/core/schemas.py`). Persisted structured agent outputs and LLM telemetry in `CorePipelineService.run_pipeline_sync()`, forwarded `structured_outputs` to `ReportExportTool.build_report()`, and added secret redaction (`redact_sensitive_text`, `sanitize_structured_payload`) in `PipelineStateManager`. | `src/core/schemas.py`, `src/core/utils/state_manager.py`, `src/core/pipeline.py`, `src/core/reporting.py`, `src/core/utils/dashboard_builder.py` |
| **M0.5 — Metric Consistency** | Added missing metric definitions (`units_sold`, `revenue_minus_budget_proxy`, `revenue_to_budget_return_proxy`, `true_profit`, `actual_cpa`) to `config/knowledge/metrics.yaml`. Updated `MetricsTool` to derive `metric_definitions` and `unavailable_metrics` from `MarketingDomainIntelligenceLayer` (single source of truth). Qualified proxy labels (`Lợi nhuận (Proxy)`, `ROI (Proxy)`, `ROAS (proxy)`) and surfaced deterministic `ASP` across `dashboard_builder.py`, `reporting.py`, `analyst_fallback.py`, and `campaign_fallback.py` without breaking existing `kpi_cards` (8 cards) or `AOV = None` (`UNSUPPORTED`) rules. | `config/knowledge/metrics.yaml`, `src/core/metrics.py`, `src/core/utils/dashboard_builder.py`, `src/core/reporting.py`, `src/core/fallbacks/analyst_fallback.py`, `src/core/fallbacks/campaign_fallback.py` |

### New Integration Test Suite Added
- `tests/integration/test_milestone0_integration_closure.py` (5 end-to-end integration tests covering M0.1–M0.5, REST API, SSE, secret redaction, and legacy `AgentStatus` backward compatibility).

---

## 2. Verification Results (`PASS` / `FAIL` / `BLOCKED` / `SKIPPED`)

| Check | Status | Exact Command & Observed Output |
|---|---|---|
| **Python Syntax / Compile** | **PASS** | `.\venv\Scripts\python.exe -m compileall -q src app.py main.py` → Exit code `0` |
| **Full Pytest Regression + M0 Integration** | **PASS** | `.\venv\Scripts\python.exe -m pytest -q` → **`88 passed, 20 warnings in 48.77s`** (all 83 existing tests passed without weakening assertions + 5 new M0 tests passed) |
| **Frontend ESLint** | **PASS** | `cd frontend; npm run lint` → Exit code `0` (`0` errors) |
| **Frontend Production Build** | **PASS** | `cd frontend; npm run build` → `vite build` succeeded in `4.63s` (`1795 modules transformed`) |
| **Protected Data / `.env` Check** | **PASS** | `git status --short data/ .env` → empty output (zero modifications) |
| **Live LLM API Calls** | **SKIPPED** | Skipped per mandatory Milestone 0 guardrail (`ENABLE_MOCK_LLM=true`, no live API cost/calls without explicit permission) |
| **Docker / Compose Checks** | **SKIPPED** | Skipped per permanent local storage guardrail (no Docker) |
| **Live Playwright Browser E2E** | **SKIPPED** | Skipped (no Playwright browser binaries installed; frontend verified via `eslint` + `vite build` and backend REST/SSE verified via `httpx.ASGITransport`) |
| **Failed / Blocked Checks** | **NONE** | `0` FAIL, `0` BLOCKED |

---

## 3. Remaining Known Limitations & Next Gate

1. **Dashboard KPI Card Count Constraint:** `tests/test_rag_and_reporting.py` asserts `len(kpi_cards) == 8` with `kpi_cards[6]["status"] == "missing"`. To preserve 100% backward compatibility without altering existing test assertions, `ASP` is surfaced in `units_sold` card description (`ASP: ...`) and `charts["product_matrix"]["meta"]`, while `profit` is explicitly labeled `"Lợi nhuận (Proxy)"`.
2. **Phase 2 Scope Boundary:** Advanced RAG (`src/rag/*`, multi-format ingestion, Pure-Python BM25, RRF hybrid retrieval, citations/abstention, knowledge lifecycle, and 50–100 Q benchmark) was intentionally **not** started in Milestone 0.
3. **Next Step (Awaiting Approval):** Proceed to **Phase 2 — Milestone 1 (Multi-Format Ingestion & Processing Pipeline)** upon user approval.
