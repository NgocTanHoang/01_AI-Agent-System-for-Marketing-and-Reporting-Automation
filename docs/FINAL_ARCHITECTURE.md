# Final System Architecture (`v1.0.0`)

## 1. Architectural Style
The **General Marketing Intelligence Platform** is built as a **Modular Monolith** optimized for single-server / local production deployment:
- **Backend:** FastAPI (`app.py`) serving REST, Server-Sent Events (SSE), and static assets from `frontend/dist`.
- **Frontend:** React 19 + Vite 8 + Tailwind CSS 3 + Chart.js 4 (`frontend/src/`).
- **Persistence:** SQLite (`marketing_intelligence.db`, `memory.db`, `knowledge_lifecycle.db`), ChromaDB (`data/chromadb/`), Pure-Python Okapi BM25 JSON (`bm25_index_v2.json`), and rotating JSONL traces (`data/processed/traces/`).

---

## 2. Four-Layer Architecture

### Layer 1 — Knowledge Intelligence (`src/core/knowledge/`, `src/rag/`, `config/knowledge/`)
- **Taxonomy & Contracts:** 10 top-level domains / 20 sub-domains, 11 `KnowledgeType` enums (`CONCEPT`, `FRAMEWORK`, `METRIC`, `FORMULA`, `DECISION_RULE`, `BENCHMARK`, `CASE_STUDY`, etc.), 12+ provenance fields, and `LLM_GENERATED` quarantine enforcement.
- **Ingestion Pipeline (`src/rag/processing.py`):** Extracts, normalizes, classifies, and chunks `.txt`, `.md`, `.csv`, `.xlsx`, `.docx`, and `.yaml` with SHA-256 deduplication and indirect prompt injection detection (`src/rag/sanitization.py`).
- **Lifecycle Governance (`src/rag/lifecycle_store.py`, `src/rag/lifecycle.py`):** 8-state SQLite lifecycle (`DRAFT`, `UNDER_REVIEW`, `VERIFIED`, `PUBLISHED`, `DEPRECATED`, `ARCHIVED`, `SOFT_DELETED`, `QUARANTINED`) with immutable version history, secret-redacted audit logs, and atomic outbox synchronization (`src/rag/index_sync.py`).
- **Hybrid Retrieval & Grounding (`src/rag/hybrid_retriever.py`, `citations.py`, `abstention.py`):** Reciprocal Rank Fusion (`k=60`) over ChromaDB dense vectors + Okapi BM25 (`k1=1.5, b=0.75`), strict `CitationValidator`, and 7-state `AbstentionEvaluator`.

### Layer 2 — AI Intelligence (`src/core/llm/`, `src/core/prompts/`, `src/core/agents.py`, `src/core/tool_registry.py`)
- **LLM Gateway (`src/core/llm/`):** Unified `BaseLLMProvider` supporting NVIDIA NIM primary, OpenRouter fallback, and `MockLLMProvider`, with task-based routing, bounded retry/backoff, and structured JSON repair.
- **Prompt Registry (`src/core/prompts/`, `config/prompts/`):** Versioned YAML templates (`1.1.0`) enforcing anti-mechanical framework selection and untrusted-data boundaries (`<<<BEGIN_UNTRUSTED_DATA>>>`).
- **Agent Orchestration (`src/core/pipeline.py`, `src/core/agents.py`):** `MarketingRouterAgent` (`sql` / `vector` / `hybrid`) + 6+1 specialized agents (`Data Analyst`, `Market Research`, `Campaign Performance`, `Product Strategy`, `Creative Researcher`, `Insight Synthesizer`) with per-agent `ContextBudgetManager` scoping (`src/rag/context_budget.py`).
- **Tool Registry (`src/core/tool_registry.py`):** Pydantic-validated, permission-checked (`ToolPermission`), timeout-bounded tools (`sql_query`, `compute_metrics`, `evaluate_formula`, `web_search`, `export_report`, `vector_search`, `knowledge_search`).

### Layer 3 — Business Intelligence (`src/core/metrics.py`, `src/core/utils/dashboard_builder.py`, `src/core/reporting.py`)
- **Deterministic KPI Engine (`MetricsTool`):** Computes verified metrics before LLM reasoning begins, strictly separating:
  - `SUPPORTED`: `revenue`, `units_sold`, `ASP` (`revenue / units_sold`), `region_revenue` (5 regions), `channel_revenue` (8 channels).
  - `PARTIALLY_SUPPORTED (Proxy)`: `ROAS` (`revenue / budget`), `ROI` (`(revenue - budget) / budget`), `budget_per_conversion`, `conversion_to_reach_ratio`.
  - `UNSUPPORTED`: `AOV` (absent `order_id`), `CTR`, `CPC` (absent `clicks`/`impressions`), `true_profit`, `true_roi`, `actual_cpa` (absent `COGS`/`customer_id`).
- **Executive Reporting (`ReportExportTool`):** Generates Markdown reports with SWOT, recommendations, `## Verified Evidence & Citations`, and explicit metric-availability disclosures.

### Layer 4 — Product Engineering (`app.py`, `src/api/`, `src/observability/`, `src/rag/reliability.py`, `frontend/`)
- **APIs:** `/api/health`, `/api/ready`, `/api/run-pipeline`, `/api/stream/*`, `/api/knowledge/*`, `/api/runs/*`, `/api/settings`.
- **Security (OWASP LLM 2026):** `SlidingWindowRateLimiter`, SQL read-only validation, upload magic-header checks, strict localhost CORS, global sanitized exception handler, secret/prompt redaction (`src/core/utils/redaction.py`), and DOM XSS sanitization (`frontend/src/utils/sanitizeHtml.js`).
- **Observability & Reliability:** `X-Request-ID` tracing, rotating secret-redacted JSONL traces (`src/observability/tracer.py`), and SHA-256 checksummed SQLite/BM25 backup & restore (`src/rag/reliability.py`).
