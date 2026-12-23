# Technical Design — AI Marketing Intelligence Platform

**Document Type:** Architecture, Data Availability & Module Design (Stage B — Revised)  
**Strategic Direction:** General Marketing Intelligence Platform (Modular Monolith: FastAPI + React 19 + SQLite + ChromaDB)

---

## 1. Current vs Target Architecture

### Current State (Phase 0)
- `app.py` exposes FastAPI REST + SSE endpoints backed by `CorePipelineService` (`src/core/pipeline.py`).
- `MarketingRouterAgent` (`src/core/router_agent.py`) routes to SQL (`DatabaseTool`), Vector (`BrandKnowledgeDB`), or Hybrid, with 2x SQL self-correction.
- `MarketingAgents` (`src/core/agents.py`) calls `ModelRouterTool` (`src/core/llm.py`) directly using hardcoded prompts and returns raw strings.
- `MetricsTool` (`src/core/metrics.py`) computes deterministic KPIs; `ReportExportTool` (`src/core/reporting.py`) enforces the 11-section report contract.

### Target Modular Monolith Architecture
```text
Frontend (React 19 + Vite + Chart.js)
   │  REST + SSE (/api/*)
   ▼
Application Layer (app.py, API schemas)
   │
   ▼
Agent Orchestration (CorePipelineService / Domain-Aware Planner / DAG Executor / ResultValidator)
   ├──▶ Marketing Domain Intelligence Layer (src/core/knowledge/)
   │       ├── marketing_knowledge   (concepts, principles, terminology)
   │       ├── framework_registry    (STP, 4P/7P, SWOT, PESTEL, Porter, JTBD, Funnel, BCG, Ansoff...)
   │       ├── formula_registry      (formulas, grain, zero-denominator & missing-data rules)
   │       ├── metrics_registry      (metric definitions, units, DataAvailabilityStatus)
   │       ├── decision_rules        (conditional, contextual, evidence-bound rules)
   │       ├── benchmark_registry    (sourced industry/market/channel/period benchmarks)
   │       └── domain_evaluation     (metric/formula/framework/hallucination evaluation)
   ├──▶ ToolRegistry (SQL, Hybrid RAG, Web Search, Deterministic Calculation Tools, Report Export)
   └──▶ Agent Workers ──▶ PromptRegistry (config/prompts/*.yaml, domain-aware)
                             │
                             ▼
                        LLMGateway (Provider Abstraction + Task Routing + Retry/Fallback)
                             ├──▶ OpenAICompatibleProvider (NVIDIA NIM / Groq / OpenRouter)
                             └──▶ MockLLMProvider (Deterministic Parity)
   │
   ▼
Shared Infrastructure: Evaluation Layer | Observability (JSONL/OTel) | Persistence (SQLite, memory.db, ChromaDB)
```

---

## 2. Verified Data Availability Audit (`data/raw/marketing_intelligence.db`)

Empirical read-only inspection of the actual local SQLite database (`35,876` sales rows, `50` campaigns, `375` monthly performance rows, `1,000` sentiment rows, `8` competitor products):

| Table | Rows | Verified Columns & Key Caveats |
|---|---:|---|
| `sales` | 35,876 | `id, brand, model_name, spec_variant, units_sold (1..2939, avg 72.2), unit_price, region (5: Central, Highlands, Mekong Delta, North, South), customer_age_group, payment_method, launch_date (2024-07-20..2026-07-06), campaign_id (0 NULLs), price_bin`. **Caveats:** Aggregated batch rows (avg 72.2 units/row), NOT customer orders; NO `customer_id`, `order_id`, `cogs`/`unit_cost`, or `discount`. Note: `config/pipeline.json` lists 4 regions (missing `Mekong Delta`). |
| `marketing_campaigns` | 50 | `id, campaign_name, channel (8 channels), budget, reach, conversions, roi, status, start_date, end_date (2024-07-20..2026-07-10)`. **Caveats:** NO `clicks`, NO `impressions`, NO `views`. |
| `sales_performance` | 375 | `id, model_name, units_sold, revenue, month_period (25 months: 2024-07..2026-07)`. |
| `social_sentiment` | 1,000 | `id, keyword, positive_score, negative_score, total_mentions, top_complaint, trending_platform, top_emotion`. **Caveats:** Static snapshot (NO timestamp column); contains synthetic Faker keywords alongside domain keywords. |
| `competitor_products` | 8 | `id, brand, model_name, key_features, price_segment, current_price, release_year, strengths, weaknesses`. |

### 4-State Capability & Metric Classification (`DataAvailabilityStatus`)

| Classification | Supported Capabilities & Metrics | Formula / Source Fields / Grain / Attribution / Caveats |
|---|---|---|
| **`SUPPORTED`** | Total Revenue, Total Units Sold, Average Selling Price (**ASP**), Monthly Revenue Trend, Breakdown by Brand/Model/Region/Age Group/Payment/Price Bin, Campaign Budget (`marketing_campaigns.budget`), Cumulative Campaign Reach (`reach`), Campaign Conversions (`conversions`), Channel Mix (8 channels), Static Sentiment & Competitor Matrix | **ASP**: `revenue / units_sold` (fields: `sales.units_sold`, `sales.unit_price`; grain: portfolio/SKU). **Revenue**: `SUM(units_sold * unit_price)`. **Note**: `marketing_campaigns.budget` represents planned/synthetic spend in `init_db.py`, NOT audited accounting expenditure. |
| **`PARTIALLY_SUPPORTED`** | `attributed_revenue_to_budget_ratio` (ROAS proxy), `revenue_minus_budget_proxy`, `revenue_to_budget_return_proxy` (ROI proxy), `budget_per_conversion`, `conversion_to_reach_ratio`, Marketing Funnel / AIDA / AISAS, STP / Persona, SWOT / 4P / Pricing, BCG Matrix | **ROAS proxy**: `revenue / budget` (single-touch `sales.campaign_id`, 0 organic rows, randomized `launch_date`, uses `budget` as spend proxy). **Profit/ROI proxies**: `revenue - budget` and `(revenue - budget) / budget` (excludes COGS/operating costs; `marketing_campaigns.roi` is a synthetic generator field). **`budget_per_conversion`**: `budget / conversions` (uses `budget` proxy, NOT verified CPA). **`conversion_to_reach_ratio`**: `conversions / reach` (lifetime `start_date..end_date`, `reach` = cumulative impressions, NOT unique users or click/session CVR). |
| **`UNSUPPORTED`** | **AOV** (`total_revenue / number_of_orders`), Verified Profit / Gross Margin / Net Profit / Verified ROI, Actual Advertising Spend & Actual CPA/CAC, **CTR**, **CPC**, **CPM**, Payback Period, CLV/LTV, Cohort Retention, Churn, RFM, Multi-Touch Attribution, MMM, Sentiment Time-Series | Missing required source fields: `order_id` (`sales` rows are multi-unit batches avg 72.2 units/row), `cogs`/`unit_cost`, audited actual ad spend, `clicks`, `impressions`, `customer_id`, touchpoint logs, sentiment `timestamp`. |
| **`REQUIRES_EXTERNAL_DATA`** | PESTEL, Porter's Five Forces, External Industry/Channel Benchmarks, TAM/SAM/SOM & Market Share, Live Competitor Pricing/Promotions, External Brand Equity/NPS | Requires external web/market research or sourced benchmark uploads. |

---

## 3. Phase 1 Detailed Technical Design

### 3.1. LLM Gateway (`src/core/llm/`) + Facade `src/core/llm.py`
Maintain `src/core/llm.py` as a backward-compatible facade exporting `LLMResponse`, `ModelRouterTool`, and gateway symbols.
- **`errors.py`:** `ProviderError` hierarchy with `is_retryable: bool`:
  - Retryable: `RateLimitError` (429), `TimeoutError`, `ConnectionError`, `ModelUnavailableError` (502/503/504).
  - Non-retryable: `AuthenticationError` (401/403), `InvalidRequestError` (400/404/422), `InvalidStructuredOutputError`.
- **`providers.py`:** `BaseLLMProvider` ABC (`generate`, `generate_structured`, `health_check`), `OpenAICompatibleProvider` (thread-safe client pooling for NVIDIA NIM, Groq, OpenRouter), and `MockLLMProvider` (implements identical contract).
- **`routing.py` & `gateway.py`:** Unified task-based routing (`analytical`, `creative`, `summarization`, `classification`, `structured_extraction`, `coding`, `fallback`) unifying `src/config.py` + `config/pipeline.json` + env vars; bounded exponential backoff + jitter; `_RateLimiter`; additive `LLMResponse` fields (`prompt_version`, `attempts`, `error_type`, `structured_data`).

### 3.2. Structured Agent Output (`src/core/schemas_agents.py`)
Define Pydantic v2 models for all 6 agents (`AnalysisResult`, `MarketResearchResult`, `CampaignAnalysisResult`, `ProductStrategyResult`, `CreativeResearchResult`, `FinalInsightReport`), each with `.to_markdown() -> str` for seamless Report/UI compatibility.

Every substantive agent output schema explicitly separates:
- `verified_observations: list[str]` — facts grounded in SQLite / retrieved sources
- `calculated_metrics: dict[str, Any]` — deterministic outputs from `MetricsTool` / `FormulaRegistry`
- `applied_frameworks: list[str]` + `framework_applicability_rationale: str | None` — optional; populated only when applicable (never forced)
- `framework_interpretation: list[str]` — analytical interpretation using selected frameworks
- `assumptions: list[str]` — explicit analytical assumptions
- `missing_information: list[str]` — unavailable inputs/metrics (e.g., `CTR`, `CPC`, `COGS`, `CLV`)
- `recommendations: list[str]` + `evidence_refs: list[str]` — recommendations tied to evidence & `knowledge_id`

**Validation & Repair Flow:** Parse JSON → Pydantic v2 validate → on error, max 1–2 bounded repair retries with `ValidationError` feedback → deterministic structured fallback (`error_type="invalid_structured_output"`).

### 3.3. Prompt Management (`src/core/prompts/` + `config/prompts/*.yaml`)
- `PromptTemplate` (`prompt_id`, `version`, `task`, `description`, `system_instruction`, `user_template`, `output_schema_name`, `compatible_models`, `domain_refs`, `framework_instructions`, `metadata`).
- `PromptRegistry` loads, validates, caches, and renders templates; supports referencing domain knowledge IDs and conditional framework-selection instructions; removes hardcoded campaign names.

### 3.4. Tool Registry (`src/core/tool_registry.py`)
- `ToolPermission`: `READ_ONLY_DB`, `VECTOR_READ`, `EXTERNAL_NETWORK`, `COMPUTE`, `ARTIFACT_WRITE`.
- `ToolExecutionResult`: `tool_name`, `ok`, `data`, `error`, `error_type`, `latency_ms`, `metadata`.
- Registers `sql_query`, `vector_search`, `web_search`, `compute_metrics` (deterministic calculation tool), `evaluate_formula` (deterministic formula tool), and `export_report` with Pydantic input/output schemas, permissions, and `ThreadPoolExecutor` timeout guard.

### 3.5. Marketing Domain Intelligence Layer (`src/core/knowledge/` + `config/knowledge/`)
Full taxonomy, 11 types, 18 metadata fields, and 6 specialized contracts defined in `docs/MARKETING_KNOWLEDGE_SPECIFICATION.md`.

**7 Logical Modules (Phase 1 defines interfaces, contracts & minimal verified seeds):**
1. `marketing_knowledge` (`concepts.yaml`) — terminology, concepts, principles, definitions.
2. `framework_registry` (`frameworks.yaml`) — structured frameworks (purpose, applicability, required_inputs, steps, expected_outputs, assumptions, limitations); Phase 1 seeds: `SWOT`, `STP`.
3. `formula_registry` (`formulas.yaml`) — deterministic formulas (expression, required_variables, units, calculation_grain, time_window, attribution_basis, denominator_rules, missing_data_behavior, assumptions, limitations, `deterministic_metric_key`).
4. `metrics_registry` (`metrics.yaml`) — metric definitions, units, data sources, calculation grain, caveats, and `DataAvailabilityStatus` (`SUPPORTED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`, `REQUIRES_EXTERNAL_DATA`) verified against Section 2.
5. `decision_rules` (`decision_rules.yaml`) — conditional `IF condition + evidence THEN action` rules with scope & exceptions.
6. `benchmark_registry` (`benchmarks.yaml`) — sourced industry/market/channel/period benchmarks; validator rejects fabricated/unsourced benchmarks.
7. `domain_evaluation` (`evaluation_contracts.py`) — Phase 1 interface stub & contracts for Phase 4 evaluation.
8. **5-Way Seed Classification (`KnowledgeOriginCategory`)**: Every Phase 1 seed item in `config/knowledge/*.yaml` is explicitly tagged as `ESTABLISHED_DOMAIN_KNOWLEDGE`, `FORMULA_DEFINITION`, `INTERNAL_SYNTHETIC_DATASET`, `CONTEXT_DEPENDENT_DECISION_RULE`, or `UNVERIFIED_OR_LLM_GENERATED`.

**Hierarchical Domain Mapping (10 Top-Level Domains ↔ 20 Sub-Domains):**
1. Marketing Strategy & Planning ↔ `marketing_fundamentals`, `marketing_strategy_planning`
2. Market & Competitor Intelligence ↔ `market_research_intelligence`, `competitive_intelligence`, `marketing_research_methodology`
3. Customer & Consumer Intelligence ↔ `consumer_behavior`, `segmentation_targeting_positioning`, `customer_experience_journey`
4. Brand Intelligence ↔ `brand_management`
5. Product & Pricing Intelligence ↔ `product_management`, `pricing_strategy`
6. Marketing Campaign Intelligence ↔ `integrated_marketing_communications`, `advertising_promotion`
7. Digital & Channel Intelligence ↔ `channel_distribution`, `digital_social_marketing`
8. Content & Communication Intelligence ↔ `content_marketing`
9. Sales & Customer Lifecycle Intelligence ↔ `crm`, `sales_customer_lifecycle`
10. Marketing Measurement & Analytics ↔ `marketing_analytics_measurement`, `case_studies_best_practices`

---

## 4. Consumption by Future Phases (Phases 2–5)

- **Phase 2 (Advanced RAG — M1–M3 Implemented):** Multi-format ingestion (`TXT`, `MD`, `CSV`, `XLSX`, `DOCX`, `YAML`) with 12-field provenance (`src/rag/parsers.py`, `processing.py`), Pure-Python dual-tokenized BM25 + ChromaDB `marketing_knowledge_v2` + RRF (`src/rag/bm25.py`, `dense_retriever.py`, `hybrid_retriever.py`, `domain_router.py`), evidence-grounded citations & 7-state abstention (`src/rag/citations.py`, `abstention.py`), and SQLite canonical knowledge lifecycle + outbox index synchronization (`src/rag/lifecycle_store.py`, `lifecycle.py`, `index_sync.py`, `service.py`) gated behind `rag_v2_enabled=False`.
- **Phase 3 (Domain-Aware Workflow):** `Planner` + `WorkflowExecutor` implement the 8-step application protocol: classify problem & domain → select only relevant frameworks/formulas → verify `DataAvailabilityStatus` & prerequisites → execute deterministic calculation tools → `ResultValidator` checks epistemic separation & anti-mechanical usage → HITL approval gates.
- **Phase 4 (Evaluation & Observability):** `domain_evaluation` scores metric/formula selection, calculation accuracy, framework selection, evidence grounding, unsupported benchmark detection, missing-data handling, recommendation relevance, and hallucination; tracing records `knowledge_ids_used` in `logs/traces.jsonl`.
- **Phase 5 (Production Readiness):** Enforces `LLM_GENERATED` quarantine, `last_verified_at` staleness checks, prompt-injection sanitization on ingested knowledge, optional API auth & rate limiting.

---

## 5. Data & API Compatibility & Risk Mitigations

- **Zero Breaking Changes:** Existing SQLite tables (`marketing_intelligence.db`, `memory.db`), ChromaDB (`brand_knowledge`), `/api/*` endpoints, and React 19 UI contracts remain 100% intact. All new schema fields are optional/additive.
- **Key Risks Mitigated:** Offline HF Hub (`HF_HUB_OFFLINE=1` + `SimpleHashEmbeddingFunction`), Live JSON formatting failures (repair loop + fallback), mechanical framework overuse (optional `applied_frameworks` + applicability rationale), disk limits (no Docker, no heavy packages).
