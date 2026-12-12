# Phase 1 Closure Audit — General Marketing Intelligence Platform

**Audit Date:** 2026-12-03  
**Audit Scope:** Runtime execution-path verification of Phase 1 deliverables (`LLMGateway`, `PromptRegistry`, `ToolRegistry`, Structured Output, Marketing Domain Intelligence Layer, Deterministic Metrics, API/Dashboard/Report consistency, REST/SSE compatibility, and Mock Mode fallback behavior).  
**Environment Verified:** Local `venv\` (`Python 3.11.9`, `pytest 9.0.3`), Node `v22.14.0`, `ENABLE_MOCK_LLM=true`, `DDGS_ENABLED=false`, NO Docker/Compose.  
**Regression Test Command:** `.\venv\Scripts\python.exe -m pytest -q` (run on untouched codebase without modifying any assertions)  
**Regression Result:** **`83 passed, 16 warnings in 54.40s` (exit code 0)**  
*(Note: All 16 warnings are benign ChromaDB `DeprecationWarning: legacy embedding function config: 'SimpleHashEmbeddingFunction' object has no attribute 'is_legacy'`.)*

---

## 1. Executive Summary

Phase 1 established strong modular foundations (`src/core/llm/`, `src/core/prompts/`, `src/core/schemas_agents.py`, `src/core/tool_registry.py`, `src/core/knowledge/`, `config/knowledge/*.yaml`, `config/prompts/*.yaml`, and updated `src/core/metrics.py`). All 83 unit, integration, and API tests pass.

However, inspecting **actual runtime execution paths** (rather than module existence or isolated unit tests) reveals that **2 core Phase 1 components are not yet wired into runtime execution**, and **3 components are only partially integrated**. Therefore, **Milestone 0 / Phase 1.5 (Integration Closure)** is required as a mandatory gate before implementing Phase 2 Advanced RAG features.

### Classification Tally
| Classification | Count | Components |
|---|---:|---|
| `IMPLEMENTED_AND_INTEGRATED` | 5 | LLMGateway integration, Provider abstraction & backward compatibility, Deterministic marketing metric calculation, REST/SSE backward compatibility, Mock Mode error handling & fallback |
| `PARTIALLY_IMPLEMENTED` | 3 | PromptRegistry usage, Structured Output persistence in pipeline, Metric consistency across API/Dashboard/Reports |
| `IMPLEMENTED_BUT_NOT_INTEGRATED` | 2 | ToolRegistry execution integration, Marketing Domain Intelligence Layer runtime integration |
| `NOT_IMPLEMENTED` | 0 | — |
| `BLOCKED` | 0 | — |

---

## 2. Detailed Component-by-Component Audit

| # | Component | Classification | Verified Runtime Evidence & Gaps |
|---|---|---|---|
| 1 | **LLMGateway integration with all relevant agents** | `IMPLEMENTED_AND_INTEGRATED` | `ModelRouterTool` subclasses `LLMGateway` (`src/core/llm/gateway.py:263`). All 6 agents in `MarketingAgents` (`src/core/agents.py`) call `self.router.generate_structured(...)`. `MarketingRouterAgent` (`src/core/router_agent.py`), `CorePipelineService._relax_query()` (`src/core/pipeline.py`), and `build_document_artifact()` (`src/core/utils/dashboard_builder.py`) call `self.router.complete(...)` through `LLMGateway`. **Minor telemetry gap:** `AgentStatus` (`src/core/schemas.py`) does not yet persist `prompt_version`, `attempts`, or `error_type` returned on `LLMResponse`. |
| 2 | **Provider abstraction and backward compatibility** | `IMPLEMENTED_AND_INTEGRATED` | `BaseLLMProvider` (`OpenAICompatibleProvider` with connection pooling + `MockLLMProvider`) is implemented in `src/core/llm/providers.py` and re-exported via `src/core/llm/__init__.py` alongside `ModelRouterTool`, `LLMResponse`, `LLMGateway`, and `TaskRouteConfig`. Legacy imports (`from src.core.llm import ModelRouterTool, LLMResponse`) work without breaking changes. |
| 3 | **PromptRegistry usage in actual agent execution** | `PARTIALLY_IMPLEMENTED` | Integrated in all 6 agents of `MarketingAgents` (`src/core/agents.py:56-58`, loading `config/prompts/agents.yaml`). **Not integrated** in `MarketingRouterAgent` (`src/core/router_agent.py:15-30` still uses hardcoded `ROUTER_CONSTRAINT` and `HYBRID_DECISION_RULES`), `CorePipelineService._relax_query()` (`src/core/pipeline.py`), or `build_document_artifact()` (`src/core/utils/dashboard_builder.py`), even though `config/prompts/router.yaml` already defines `router_classify`, `sql_planner`, and `query_relaxation`. |
| 4 | **ToolRegistry integration with tool execution** | `IMPLEMENTED_BUT_NOT_INTEGRATED` | `src/core/tool_registry.py` (`ToolPermission`, `ToolSpec`, `ToolExecutionResult`, `ToolRegistry`, `build_default_tool_registry`) exists and passes `tests/unit/test_tool_registry.py`. **Zero runtime callers:** neither `app.py`, `main.py`, `src/core/pipeline.py`, `src/core/router_agent.py`, nor `src/core/agents.py` instantiates or dispatches through `ToolRegistry`. Tools (`MetricsTool`, `EnterpriseDataTools`, `DDGSSearchTool`, `BrandKnowledgeDB`) are still called directly. |
| 5 | **Structured Output validation in the actual pipeline** | `PARTIALLY_IMPLEMENTED` | All 6 agents in `src/core/agents.py` validate and repair LLM outputs against Pydantic v2 schemas (`src/core/schemas_agents.py`) and render `.to_markdown()` into `LLMResponse.content`. **Gap:** `CorePipelineService.run_pipeline_sync()` (`src/core/pipeline.py:331-383`) only persists `res_obj.content` and **drops `res_obj.structured_data`**, so structured fields (`verified_observations`, `calculated_metrics`, `applied_frameworks`, `assumptions`, `missing_information`) are not stored in `AgentStatus`, `dashboard.json`, or `agent_logs.json`. |
| 6 | **Marketing Domain Intelligence Layer integration** | `IMPLEMENTED_BUT_NOT_INTEGRATED` | `src/core/knowledge/` (`taxonomy.py`, `schemas.py`, `interfaces.py`, `registry.py`) and `config/knowledge/*.yaml` (`formulas.yaml`, `metrics.yaml`, `frameworks.yaml`, `decision_rules.yaml`, `concepts.yaml`, `benchmarks.yaml`) exist and pass `tests/unit/test_marketing_knowledge.py`. **Zero runtime integration:** `CorePipelineService`, `MarketingAgents`, `MarketingRouterAgent`, and `MetricsTool` do not import or query `MarketingDomainIntelligenceLayer` at runtime (only `build_default_tool_registry()` references it, and that builder has no runtime callers; prompt templates only print static `domain_refs` ID strings). |
| 7 | **Deterministic marketing metric calculation** | `IMPLEMENTED_AND_INTEGRATED` | `MetricsTool.compute()` (`src/core/metrics.py`) runs deterministically in `CorePipelineService.run_pipeline_sync()` (`src/core/pipeline.py:291`) prior to agent execution. It computes `ASP` (`revenue / units_sold`), sets `AOV = None` (`UNSUPPORTED`), computes qualified proxy keys (`revenue_minus_budget_proxy`, `revenue_to_budget_return_proxy`, `attributed_revenue_to_budget_ratio`, `budget_per_conversion`, `conversion_to_reach_ratio`), and guards `None`/`NaN`/`Inf`/zero denominators. |
| 8 | **Consistency of metrics across API, Dashboard, and Reports** | `PARTIALLY_IMPLEMENTED` | Numeric values originate from `MetricsTool.compute()`, but **4 inconsistencies** remain: (a) `src/core/utils/dashboard_builder.py:32-33` labels `profit` as `"Lợi nhuận"` (proxy caveat only in description) and omits an `ASP` KPI card; (b) `src/core/reporting.py:180` manually recomputes `avg_selling_price = metrics["revenue"] / metrics["units_sold"]` instead of reading `metrics.get("ASP")`, and lines `165-166, 182-183` print unqualified `"ROI"`, `"lợi nhuận"`, and `"Tỷ lệ chuyển đổi"`; (c) `src/core/fallbacks/analyst_fallback.py:9` outputs unqualified `"Current ROAS is ... and ROI is ..."`; (d) `src/core/metrics.py` maintains a hardcoded `metric_definitions` dict separate from `config/knowledge/metrics.yaml` (dual source of truth). |
| 9 | **REST/SSE backward compatibility** | `IMPLEMENTED_AND_INTEGRATED` | Existing `/api/*` and legacy routes, `run_id`-scoped SSE streaming, `DashboardData` contract, and React 19 + Vite frontend (`eslint` 0 errors, `vite build` PASS) remain backward compatible. |
| 10 | **Error handling and fallback behavior in Mock Mode** | `IMPLEMENTED_AND_INTEGRATED` | `MockLLMProvider` supports both text and structured output without API keys; `LLMGateway` separates retryable vs non-retryable `ProviderError`s with bounded backoff; `CorePipelineService` isolates per-agent exceptions (`src/core/pipeline.py:238-251, 321-330, 369-378`) using deterministic fallbacks. |

---

## 3. Mandatory Remediation Gate: Milestone 0 / Phase 1.5 (Integration Closure)

Before implementing Phase 2 RAG modules, complete the following closure tasks so Phase 1 is genuinely end-to-end integrated:

1. **Wire `ToolRegistry` into runtime dispatch:** Instantiate `build_default_tool_registry(...)` in `CorePipelineService` / `MarketingRouterAgent` and route deterministic metric/formula evaluation, SQL queries, vector search, and web search through `ToolRegistry.execute(...)` with schema validation, permission checks, and timeout enforcement.
2. **Wire `MarketingDomainIntelligenceLayer` into runtime reasoning:** Query `MarketingDomainIntelligenceLayer` inside `CorePipelineService` / `MarketingRouterAgent` / `MarketingAgents` to inject verified `DataAvailabilityStatus`, applicable `DecisionRuleKnowledge`, and candidate `FrameworkKnowledge` (only when prerequisites are met) into agent context.
3. **Complete `PromptRegistry` migration:** Replace hardcoded prompts in `MarketingRouterAgent` (`src/core/router_agent.py`), `CorePipelineService._relax_query()` (`src/core/pipeline.py`), and `build_document_artifact()` (`src/core/utils/dashboard_builder.py`) with `PromptRegistry` templates from `config/prompts/router.yaml` and `config/prompts/agents.yaml`.
4. **Persist `structured_data` and LLM telemetry:** Add optional additive fields (`structured_data`, `prompt_version`, `attempts`, `error_type`) to `AgentStatus` (`src/core/schemas.py`) and populate them in `CorePipelineService.run_pipeline_sync()` without breaking existing consumers.
5. **Resolve the 4 metric consistency gaps:**
   - Update `dashboard_builder.py` `profit` KPI label to `"Lợi nhuận (Proxy)"` and add an `ASP` KPI card.
   - Update `reporting.py` to read `metrics.get("ASP")` and qualify `"ROI (Proxy)"`, `"lợi nhuận (proxy)"`, and `"tỷ lệ chuyển đổi / reach"`.
   - Update `analyst_fallback.py` to qualify `"ROAS (proxy)"` and `"ROI (proxy)"`.
   - Unify `src/core/metrics.py` `metric_definitions` to read from `config/knowledge/metrics.yaml` via `MetricsRegistry` (single source of truth).
