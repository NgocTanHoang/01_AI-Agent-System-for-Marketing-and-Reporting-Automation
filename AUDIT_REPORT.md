# Project Audit Report — AI Marketing Intelligence System

**Audit Date:** 2026-12-03  
**Scope:** Environment, Backend (`app.py`, `main.py`, `src/`), Frontend (`frontend/src/`), Database & RAG (`data/`), Tests (`tests/`), Infrastructure & Documentation.  
**Constraint:** No Docker operations; use existing `venv\` and `frontend\node_modules\`; preserve all existing databases, `.env`, and generated reports.

---

## 1. Environment & Dependency Audit

| Component | Status | Details |
|---|---|---|
| **Python** | OK | `Python 3.11.9` inside existing `venv\` (`.\venv\Scripts\python.exe`) |
| **Pytest** | OK | `pytest 9.0.3`, `httpx`, `fastapi`, `uvicorn`, `openai`, `chromadb`, `ddgs`, `tabulate`, `faker`, `sentence-transformers` installed |
| **Node.js / npm** | OK | `Node v22.14.0`, `npm 10.9.2` |
| **Frontend `node_modules`** | OK | Present in `frontend\node_modules` (`react 19.2.5`, `vite 8.0.10`, `react-router-dom 7.14.2`, `chart.js 4.5.1`, `tailwindcss 3.4.19`) |
| **Playwright Browsers** | SKIPPED | `%LOCALAPPDATA%\ms-playwright` is empty; browser binaries not downloaded due to disk-space constraint |
| **Docker** | SKIPPED | Excluded per user constraint (disk-space limit) |
| **Duplicate venv** | NOTE | `scripts\.venv\` exists alongside root `venv\`; left untouched for user review |

### Local Data & Artifacts Inventory (Protected)
- `data/raw/marketing_intelligence.db`: 5 tables (`sales`: 35,876 rows, `marketing_campaigns`: 50 rows, `social_sentiment`: 1,000 rows, `sales_performance`: 375 rows, `competitor_products`: 8 rows).
- `data/raw/marketing_content/`: 9 `.txt` brand/marketing knowledge files.
- `data/chromadb/`: Persistent ChromaDB directory.
- `data/memory.db`: Persistent `learning_signals` and `run_history` SQLite DB.
- `data/processed/`: Persisted reports (`report_*.md`), `agent_traces/`, `obsidian_runs/`, and `pipeline_state.json`.

---

## 2. Baseline Verification Results (Pre-Fix)

- **Pytest baseline**:
  - `27/33` non-pipeline tests passed (`test_config.py`, `test_database_integrity.py`, `test_healthcheck.py`, `test_memory.py`, `test_metrics.py`, `test_reporting.py`, `test_runtime_data.py`, `test_search_branding.py`, `test_sql_self_correction.py`).
  - `6/33` pipeline/API tests (`test_app_api.py`, `test_main_pipeline.py`, `test_dashboard_contract.py`) hung/failed because `EnterpriseDataTools.is_vector_db_empty()` was missing and `MarketingRouterAgent.gather_evidence()` eagerly launched `BrandKnowledgeDB` + `SentenceTransformer` in a background thread.
- **Frontend ESLint baseline (`npm run lint`)**:
  - Failed with **5 errors** (`App.jsx`: 3 errors, `Layout.jsx`: 1 error, `main.jsx`: 1 error).

---

## 3. Issues & Bugs Identified

| ID | Severity | Location | Description & Root Cause |
|---|---|---|---|
| **BUG-01** | Critical | `src/tools.py`, `src/core/router_agent.py` | `MarketingRouterAgent.decide_route()` calls `self.data_tools.is_vector_db_empty()`, which does not exist (`AttributeError`). Additionally, `gather_evidence()` launches `decide_route`, `get_sql`, and `get_vector` in parallel unconditionally, eagerly initializing `BrandKnowledgeDB`/`SentenceTransformer` even on pure-SQL queries and causing hangs. |
| **BUG-02** | High | `frontend/src/layout/Layout.jsx`, `frontend/src/main.jsx` | `NAV_ITEMS` links to `/overview`, `/analytics`, `/agents`, `/research`, `/reports`, while routes in `main.jsx` are nested under `/dashboard/*`. Also lacks a navigation link back to `/` Workspace. |
| **BUG-03** | High | `frontend/src/layout/Layout.jsx` | (a) SSE `useEffect` depends on `[loadAll, runId, status]` and calls `setStatus(payload)` on every event, tearing down and recreating `EventSource` connections on every SSE message. (b) Report `useEffect` checks `activeReport.id !== reports[0].id`, locking users out of viewing any historical report other than the latest one. |
| **BUG-04** | High | `src/core/pipeline.py` | `run_pipeline_async()` spawns a thread without setting `self.state.status = "RUNNING"` under `self.lock` beforehand, creating a race condition for immediate `/api/pipeline-status` or duplicate `POST /api/run-pipeline` calls. |
| **BUG-05** | Medium | `src/core/utils/string_cleaner.py` | `format_chat_response()` only reads `Insight Synthesizer Agent` output. In Fast-Track mode (where `Insight Synthesizer Agent` is `skipped`), `response_markdown` omits the `Data Analyst Agent` answer. |
| **BUG-06** | Medium | `src/core/repository.py` | `validate_dynamic_query()` checks `"LIMIT" not in upper` on raw SQL (bypassed if `'LIMIT'` appears inside a string literal) and omits keywords `REPLACE`, `EXPLAIN`, `SAVEPOINT`, `RELEASE`, `BEGIN`, `COMMIT`, `ROLLBACK` as well as `sqlite_temp_schema` / `load_extension`. |
| **BUG-07** | Medium | `src/core/pipeline.py` | `_run_parallel_strategy_agents()` uses `asyncio.gather(...)` without `return_exceptions=True`; an unhandled exception in a single agent aborts the entire pipeline instead of isolating the failure and falling back. |
| **BUG-08** | Medium | `src/core/metrics.py`, `src/core/fallbacks/analyst_fallback.py` | `MetricsTool.compute()` does not guard against `None`/`NaN`/`Inf` numeric values or negative `max_roi`; `get_data_analyst_fallback()` crashes with `TypeError` when `ROAS` or `ROI` is `None` (e.g., zero spend). |
| **BUG-09** | Low/Med | `src/tools.py`, `main.py` | UTF-8 mojibake in `src/tools.py` Vietnamese strings and `main.py` `_ensure_signal_updates()` (`"âœ“"` / `"Ã¢Å“â€¦"` instead of `"✔"` / `"✅"`). |
| **BUG-10** | Medium | `frontend/src/App.jsx`, `Layout.jsx`, `main.jsx`, `app.py` | 5 ESLint errors (unused `summarizeCompletion`, unused `i`, synchronous `setState` in `useEffect`, `react-refresh/only-export-components`). `app.py` `/api/stream/pipeline-status` lacks `run_id` filtering, and frontend SSE handlers lack `JSON.parse` try/catch and `onerror` recovery. |
| **BUG-11** | Low | `frontend/src/pages/Overview.jsx`, `README.md` | `Overview.jsx` hardcodes `agent_status[4]` for highlights (empty in Fast-Track). `README.md` references outdated `src/obsidian/`, `ObsidianPipelineService`, and `data/processed/obsidian_runs/`. |

---

## 4. Unused, Legacy & Temporary Files Audit

### Safe to Clean Up (Phase G)
- **Dead Frontend Components (0 imports anywhere in `frontend/src/`)**:
  - `frontend/src/components/ChartCard.jsx`
  - `frontend/src/layout/Header.jsx`
- **Temporary Root Audit/Debug Artifacts (already gitignored)**:
  - `tmp_dashboard_27d681a6.json`, `tmp_dashboard_f2596e9c.json`, `tmp_live_request.json`, `tmp_live_trace.json`, `tmp_logs_27d681a6.json`, `tmp_logs_f2596e9c.json`, `tmp_smoke_request.json`, `uvicorn_audit_stderr.log`, `uvicorn_audit_stdout.log`

### Intentionally Retained (Verified Roles)
- `src/agents.py`, `src/tasks.py`: Legacy CrewAI agent/task definitions (kept intact, not imported by FastAPI runtime).
- `src/reporting.py`: Legacy report section validator actively tested by `tests/test_reporting.py`.
- `templates/`: Legacy static HTML/JS/CSS template.
- `generate_mock_data.py`, `run_hybrid_test.py`, `test_interface.py`, `mock_marketing.db`: Standalone QA/mocking utilities.
- `scripts/.venv/`, `notebooks/`, `scratch/`: User workspace environments and experiment artifacts.
