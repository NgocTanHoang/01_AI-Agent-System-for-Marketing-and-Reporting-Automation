# Testing & Validation Report — AI Marketing Intelligence System

**Validation Date:** 2026-12-03  
**Mode:** Local Environment (`venv\`, `frontend\node_modules\`), `ENABLE_MOCK_LLM=true`, `DDGS_ENABLED=false`  
**Audit Reference:** [AUDIT_REPORT.md](AUDIT_REPORT.md)

---

## A. Environment

| Item | Value / Status |
|---|---|
| **Python Version** | `Python 3.11.9` |
| **Virtual Environment** | Existing `venv\` (`.\venv\Scripts\python.exe`) — reused without creating a new venv or bulk-upgrading packages |
| **Backend Dependencies** | `pytest 9.0.3`, `fastapi`, `uvicorn`, `httpx`, `openai`, `chromadb`, `sentence-transformers`, `ddgs`, `tabulate`, `faker` |
| **Node.js / npm** | `Node v22.14.0` / `npm 10.9.2` |
| **Frontend Dependencies** | Existing `frontend\node_modules\` (`react 19.2.5`, `vite 8.0.10`, `react-router-dom 7.14.2`, `chart.js 4.5.1`, `tailwindcss 3.4.19`) |
| **Docker** | **SKIPPED** (excluded per user disk-space constraint) |
| **Playwright Browsers** | Not installed (`%LOCALAPPDATA%\ms-playwright` empty); browser binary download skipped per disk-space constraint |

---

## B. Test Results

Post-cleanup validation (`compileall` exit code `0`, `pytest` **70 passed**, `eslint` 0 errors, `vite build` 3.88s, local E2E PASS):

| Category | Total | Passed | Failed | Skipped | Notes |
|---|---:|---:|---:|---:|---|
| **Backend** (Config, Healthcheck, Runtime Data, Branding) | 13 | 13 | 0 | 0 | `test_config.py`, `test_healthcheck.py`, `test_runtime_data.py`, `test_search_branding.py` |
| **API** (REST + SSE + Legacy + Error codes) | 5 | 5 | 0 | 0 | `test_app_api.py`, `test_api_comprehensive.py` |
| **Database** (SQLite, Security Guardrails, Memory) | 26 | 26 | 0 | 0 | `test_database_integrity.py` (3), `test_database_security.py` (20), `test_repository_memory.py` (2), `test_memory.py` (1) |
| **Metrics** (Fixture accuracy + Null/Zero/NaN safety) | 3 | 3 | 0 | 0 | `test_metrics.py`, `test_metrics_comprehensive.py` |
| **AI Agents** (7 agents, Router, SQL self-correction, Live key check) | 9 | 9 | 0 | 0 | `test_sql_self_correction.py` (4), `test_agents_and_pipeline.py` (5) |
| **Pipeline** (Fast-Track, Full Parallel, Isolation, Relaxation, Recovery) | 6 | 6 | 0 | 0 | `test_main_pipeline.py` (3), `test_agents_and_pipeline.py` (3) |
| **RAG** (ChromaDB, Chunking, Filtering, Empty handling) | 4 | 4 | 0 | 0 | `test_database_integrity.py` (3), `test_rag_and_reporting.py` (1) |
| **Reporting** (11-section contract, Dashboard JSON, Artifacts) | 4 | 4 | 0 | 0 | `test_reporting.py` (2), `test_dashboard_contract.py` (1), `test_rag_and_reporting.py` (1) |
| **Frontend** (`npm run lint`, `npm run build`, Browser smoke) | 3 | 2 | 0 | 1 | `eslint .` + `vite build` passed; Playwright browser test skipped (no browser binaries) |
| **E2E** (FastAPI + Vite proxy + 6 queries via SSE + Restart recovery) | 1 | 1 | 0 | 0 | Verified all 6 query types, SQL/Vector evidence, artifacts, and restart persistence |
| **Total** | **74** | **73** | **0** | **1** | **All executed automated checks passed** |

---

## C. Bugs Found & Fixed

| ID | Bug Name | Files | Root Cause | Severity | Fix Applied | Re-test |
|---|---|---|---|---|---|---|
| **BUG-01** | Missing `is_vector_db_empty()` & eager Vector/PyTorch thread hang | `src/tools.py`, `src/core/router_agent.py` | `decide_route()` called non-existent `EnterpriseDataTools.is_vector_db_empty()`; `gather_evidence()` spawned `get_vector` in parallel before route decision, loading `SentenceTransformer` eagerly. | Critical | Implemented lightweight `is_vector_db_empty()`; updated `gather_evidence()` to decide `route` first and only run SQL/Vector needed for that route. | PASS |
| **BUG-02** | Broken Dashboard navigation links | `frontend/src/layout/Layout.jsx`, `frontend/src/RootRouter.jsx` | `NAV_ITEMS` pointed to `/overview`, `/analytics`, etc., while routes lived under `/dashboard/*`, and had no Workspace link. | High | Updated `NAV_ITEMS` to `/dashboard/*` + added `/` Workspace link + top-level redirects in `RootRouter.jsx`. | PASS |
| **BUG-03** | SSE thrashing & historical report lockout | `frontend/src/layout/Layout.jsx` | `useEffect` depended on `status` while updating `status` on every SSE frame; report `useEffect` forced `activeReport` back to `reports[0]`. | High | Scoped SSE `useEffect` to `[isRunning, runId, loadAll]`; moved default report selection into `loadAll` without overriding user choice. | PASS |
| **BUG-04** | Async pipeline state race condition | `src/core/pipeline.py` | `run_pipeline_async()` started the worker thread before setting `status = "RUNNING"` under `self.lock`. | High | Added `_init_run_state(run_id)` inside `self.lock` in `run_pipeline_async()` before starting thread. | PASS |
| **BUG-05** | Fast-Track empty chat response | `src/core/utils/string_cleaner.py` | `format_chat_response()` only read `Insight Synthesizer Agent`, which is `skipped` in Fast-Track mode. | Medium | Added fallback to `Data Analyst Agent` output when `Insight Synthesizer Agent` output is empty. | PASS |
| **BUG-06** | SQL guardrail literal & keyword gaps | `src/core/repository.py` | `"LIMIT" not in upper` could be bypassed by `'LIMIT'` in string literals; `REPLACE`, `EXPLAIN`, `SAVEPOINT`, `sqlite_temp_schema`, `load_extension` were not explicitly blocked. | Medium | Stripped quoted string literals before structural keyword/semicolon/`LIMIT \d+` checks; expanded blocked keywords & patterns. | PASS |
| **BUG-07** | Single-agent exception crashes full pipeline | `src/core/pipeline.py` | `asyncio.gather()` lacked `return_exceptions=True`, aborting the whole run if one agent raised. | Medium | Added `return_exceptions=True` and per-agent exception-to-fallback handling (marking only that agent `failed`). | PASS |
| **BUG-08** | Metrics null/NaN/zero-spend crashes | `src/core/metrics.py`, `src/core/fallbacks/analyst_fallback.py` | Unchecked `None`/`NaN`/`Inf` in rows and `f"{metrics['ROAS']:.2f}x"` crashed when `ROAS` was `None`. | Medium | Added `_safe_float`/`_safe_int`, positive-only `max_roi` normalization, and safe `N/A` formatting in `analyst_fallback.py`. | PASS |
| **BUG-09** | UTF-8 mojibake in tools & signal check | `src/tools.py`, `main.py` | Corrupted Vietnamese strings in `src/tools.py` and mojibake check in `main.py` `_ensure_signal_updates()`. | Low/Med | Restored proper UTF-8 strings in `src/tools.py` and checked `"✔"` / `"✅"` alongside legacy `"âœ“"` in `main.py`. | PASS |
| **BUG-10** | Frontend ESLint errors & SSE error recovery | `frontend/src/App.jsx`, `frontend/src/main.jsx`, `app.py` | 5 ESLint errors (`no-unused-vars`, `set-state-in-effect`, `only-export-components`); missing `run_id` filter on `/api/stream/pipeline-status` and missing `JSON.parse`/`onerror` recovery. | Medium | Fixed all 5 ESLint errors, extracted `RootRouter.jsx`, added `run_id` filter on SSE endpoint, and added safe `JSON.parse` + polling recovery. | PASS |
| **BUG-11** | Hardcoded agent index & README drift | `frontend/src/pages/Overview.jsx`, `README.md` | `Overview.jsx` indexed `agent_status[4]` (empty in Fast-Track); `README.md` referenced `src/obsidian/` and `ObsidianPipelineService`. | Low | Switched `Overview.jsx` to lookup by agent name; updated `README.md` to `src/core/`, `CorePipelineService`, and `agent_traces/`. | PASS |

---

## D. Cleanup Summary

- **Modified Files**:
  - Backend: `app.py`, `main.py`, `src/tools.py`, `src/core/router_agent.py`, `src/core/repository.py`, `src/core/metrics.py`, `src/core/pipeline.py`, `src/core/utils/string_cleaner.py`, `src/core/fallbacks/analyst_fallback.py`
  - Frontend: `frontend/src/App.jsx`, `frontend/src/layout/Layout.jsx`, `frontend/src/main.jsx`, `frontend/src/RootRouter.jsx` (new), `frontend/src/pages/Overview.jsx`
  - Tests: `tests/test_app_api.py`, `tests/test_main_pipeline.py`, `tests/test_dashboard_contract.py`, plus 5 new suites (`test_api_comprehensive.py`, `test_database_security.py`, `test_metrics_comprehensive.py`, `test_repository_memory.py`, `test_agents_and_pipeline.py`, `test_rag_and_reporting.py`)
  - Docs: `README.md`, `AUDIT_REPORT.md` (new), `TESTING_REPORT.md` (new)
- **Deleted Files**:
  - Dead frontend components (0 imports): `frontend/src/components/ChartCard.jsx`, `frontend/src/layout/Header.jsx`
  - Temporary root debug/audit files: `tmp_dashboard_27d681a6.json`, `tmp_dashboard_f2596e9c.json`, `tmp_live_request.json`, `tmp_live_trace.json`, `tmp_logs_27d681a6.json`, `tmp_logs_f2596e9c.json`, `tmp_smoke_request.json`, `uvicorn_audit_stderr.log`, `uvicorn_audit_stdout.log`
- **Dependencies**: Audited `requirements*.txt` and `frontend/package.json`; no packages were upgraded or removed unnecessarily.
- **Intentionally Retained**:
  - `data/raw/marketing_intelligence.db`, `data/memory.db`, `data/chromadb/`, `data/processed/*`, `.env`, `mock_marketing.db`
  - Legacy/utility files: `src/agents.py`, `src/tasks.py`, `src/reporting.py`, `templates/`, `generate_mock_data.py`, `run_hybrid_test.py`, `test_interface.py`, `scripts/.venv/`, `notebooks/`, `scratch/`

---

## E. Remaining Issues & Notes

1. **Docker Validation (SKIPPED)**: Per disk-space constraint, no Docker images/containers were built or tested.
2. **Playwright Browser Automation (SKIPPED)**: Browser binaries are not installed in `%LOCALAPPDATA%\ms-playwright` and were not downloaded due to disk-space limits.
3. **Live LLM Provider Calls (BLOCKED / NOT EXECUTED)**: Tested provider configuration and missing-key fallback behavior only; no live requests were sent to NVIDIA NIM, Groq, or OpenRouter.
4. **Offline Embedding Note**: In offline/restricted network environments, `SentenceTransformer('all-MiniLM-L6-v2')` attempts a HuggingFace Hub check unless `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` are set (documented in `README.md`).
5. **Duplicate `scripts\.venv\`**: Left untouched for user review.

---

## F. Final Status

| Subsystem | Status | Justification |
|---|---|---|
| **Backend** | **PASS** | `compileall` clean; all REST/SSE endpoints, async queuing, and error codes verified |
| **Frontend** | **PASS** | `eslint .` 0 errors; `vite build` clean; navigation, SSE, and Vite `/api` proxy verified (Playwright browser UI skipped) |
| **Database** | **PASS** | SQLite schema, WAL mode, read-only enforcement, 20 security/injection tests, and `memory.db` concurrency verified |
| **AI Pipeline** | **PASS** | Mock Mode Fast-Track & Full Parallel execution, agent failure isolation, SQL self-correction, and query relaxation verified |
| **RAG** | **PASS** | ChromaDB ingestion, chunking, metadata filtering, empty-result handling, and `SimpleHashEmbeddingFunction` verified |
| **Reporting** | **PASS** | 11-section report contract, deterministic KPIs, SWOT, dashboard JSON, chart/document artifacts, and restart recovery verified |
| **End-to-End** | **PASS** | Local FastAPI + Vite dev server + 6 query types via SSE + backend restart recovery verified |
