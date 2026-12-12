# Phase 3 — Milestone 7 & Core Milestone 8 Closure Report

**Date:** 2026-12-03  
**Scope:** Web Application Build (Milestone 7 + Core Milestone 8 Operational Hardening)  
**Status:** **COMPLETE & VERIFIED** (`167/167 pytest PASS`, `compileall` PASS, `eslint` 0 errors, `vite build` PASS, `LOCAL_MOCK_E2E=PASS`, `PRODUCTION_DATA_INTEGRITY=PASS`)

---

## 1. Files Created & Modified

### Backend (Python / FastAPI)
- **Created:**
  - `src/api/__init__.py`
  - `src/api/knowledge_routes.py` — `/api/knowledge/{status,items,items/{source_id},upload,items/{source_id}/transition,reindex}` with extension whitelist (`.txt`, `.md`, `.csv`, `.xlsx`, `.docx`, `.yaml`), 10 MB upload limit, path traversal rejection, `LLM_GENERATED` quarantine preservation, and read-only status/list calls that do not materialize `knowledge_lifecycle.db` when absent.
  - `src/api/runs_routes.py` — `/api/runs`, `/api/runs/{run_id}`, `PATCH /api/runs/{run_id}/pin`.
  - `src/api/settings_routes.py` — `GET /api/settings`, `PUT /api/settings` (Pydantic v2 validated, secret-free boolean `api_key_configured`, never mutates `.env`).
  - `tests/unit/test_web_app_apis.py` — Isolated `tmp_path` FastAPI `TestClient` tests for Knowledge/Upload/Runs/Settings APIs, upload security checks, and secret redaction.
- **Modified:**
  - `app.py` — Mounted Knowledge, Runs, and Settings routers; forwarded `analysis_mode` and `data_source` safely via signature inspection (`inspect.signature`) for backward compatibility.
  - `src/memory.py` — Added `_ensure_run_history_columns()`, `list_run_history_records()`, `set_run_pinned()`, and `user_query`/`pinned` persistence in `log_run()`.
  - `src/core/schemas.py` — Added `analysis_mode` (`auto|fast|full`) and `data_source` (`auto|sql|vector|hybrid`) to `PipelineRunRequest`.
  - `src/core/pipeline.py` — Wired `analysis_mode` & `data_source` into `run_pipeline_async()` / `run_pipeline_sync()` and persisted `user_query` to `memory.db`.
  - `src/core/metrics.py` — Added `region_revenue`, `region_units` (all 5 regions), and `channel_revenue` (all 8 channels).
  - `src/core/utils/dashboard_builder.py` — Added `region_breakdown` bar chart and full-channel `channel_performance` radar chart while preserving the 8-card `kpi_cards` contract and `DashboardData` top-level keys.

### Frontend (React 19 + Vite 8 + Tailwind CSS 3 + Chart.js 4)
- **Created:**
  - `frontend/src/components/ToastContainer.jsx`
  - `frontend/src/components/AbstentionBanner.jsx`
  - `frontend/src/components/EvidenceViewer.jsx`
  - `frontend/src/pages/Knowledge.jsx`
  - `frontend/src/pages/Settings.jsx`
- **Modified:**
  - `frontend/src/api/api.js` — Added `knowledge*`, `runs*`, `pinRun`, `getSettings`, `updateSettings` and `analysisMode`/`dataSource` options on `runPipeline`.
  - `frontend/src/App.jsx` — Upgraded Workspace with 6-stage SSE progress, `analysisMode`/`dataSource` selectors, `Recent Runs` sidebar with `Reopen Run`, `Retry`, `AbstentionBanner`, `EvidenceViewer`, and `ToastContainer`.
  - `frontend/src/pages/Agents.jsx` — Upgraded Agent Execution Viewer (`AbstentionBanner`, `EvidenceViewer`, structured `verified_observations` / `calculated_metrics` / `applied_frameworks` / `assumptions` / `missing_information`, `Tools Executed`, `Reopen`, no raw internal prompts).
  - `frontend/src/pages/Overview.jsx` — Added Data Availability badges (`SUPPORTED`, `PARTIALLY_SUPPORTED (Proxy)`, `UNSUPPORTED`), formula tooltips, explicit `N/A (Unsupported)` disclosure, and `Reopen` button on Recent Pipeline Runs.
  - `frontend/src/pages/Analytics.jsx` — Added `region_breakdown` chart, `ASP (Supported)` & `AOV (UNSUPPORTED)` header KPIs, and `ROAS (Proxy)` labeling.
  - `frontend/src/pages/Research.jsx` — Integrated `AbstentionBanner` and `EvidenceViewer`.
  - `frontend/src/pages/Reports.jsx` — Added All/Pinned filter, Pin/Unpin (`PATCH /api/runs/{run_id}/pin`), `AbstentionBanner`, `EvidenceViewer`, Export `.md`, and Print/PDF (`window.print()`).
  - `frontend/src/layout/Layout.jsx` — Added `Knowledge` & `Settings` navigation items, global `ToastContainer` + `notify()`, `reopenRun()`, and Backend Degraded/Offline banner with `Retry`.
  - `frontend/src/RootRouter.jsx` — Registered `/dashboard/knowledge`, `/dashboard/settings`, and top-level redirects.

---

## 2. Completion Mapping (M7.1–M7.8 & M8.2–M8.6)

| ID | Requirement | Status | Implementation Highlights |
|---|---|---|---|
| M7.1 | Interactive Workspace | **PASS** | `App.jsx`: query bar, `analysisMode`/`dataSource`, 6-stage SSE progress, `Retry`, `Reopen Run`, `AbstentionBanner`. |
| M7.2 | Research & Evidence Viewer | **PASS** | `EvidenceViewer.jsx` integrated in `App.jsx`, `Agents.jsx`, `Research.jsx`, `Reports.jsx` with `citations` + `retrieval_trace`. |
| M7.3 | Knowledge Management UI | **PASS** | `Knowledge.jsx` + `/api/knowledge/*`: multi-format upload, search/filters/pagination, chunks & audit logs, lifecycle transitions, `Re-index`, quarantine badges. |
| M7.4 | Analytics Metric Integrity | **PASS** | `metrics.py`, `dashboard_builder.py`, `Overview.jsx`, `Analytics.jsx`: `region_breakdown`, 8-channel `channel_performance`, `ASP`, Proxy labels, `N/A (Unsupported)` (never `0`). |
| M7.5 | Agent Execution Viewer | **PASS** | `Agents.jsx`: per-agent status, duration, tools executed, structured outputs, no raw prompts/CoT. |
| M7.6 | Reports & Export UI | **PASS** | `Reports.jsx`: All/Pinned filter, Pin/Unpin, Markdown preview, Evidence/Citations, Export `.md`, Print/PDF. |
| M7.7 | UI States Coverage | **PASS** | Loading skeletons, Empty states, Error + Retry, Degraded/Offline banner, Toast notifications across pages. |
| M7.8 | Responsive & Accessibility | **PASS** | Desktop/tablet/mobile grids & bottom nav in `Layout.jsx`, semantic buttons/labels, focus states. |
| M8.2–M8.6 | Operational Hardening & Settings | **PASS** | `/api/settings` + `Settings.jsx` (secret-free `api_key_configured`), `/api/runs/*` history/pin/reopen, upload security & `ToastContainer`. |

---

## 3. Verification Results

| Check | Command | Result | Details |
|---|---|---|---|
| Python Bytecode Compile | `.\venv\Scripts\python.exe -m compileall -q app.py main.py src tests` | **PASS** | Exit code `0` |
| Full Pytest Regression | `.\venv\Scripts\python.exe -m pytest -q` | **PASS** | `167 passed, 113 warnings in 95.51s` (includes 3 new API/security tests in `tests/unit/test_web_app_apis.py` + all 164 existing tests) |
| Frontend ESLint | `npm run lint` (in `frontend/`) | **PASS** | `0` errors, `0` warnings |
| Frontend Production Build | `npm run build` (in `frontend/`) | **PASS** | `1800 modules transformed`, `dist/` built cleanly in `2.37s` |
| Local Mock E2E (`TestClient`) | Isolated `tmp_path` (`DATA_DIR = tmp`, `ENABLE_MOCK_LLM=true`) | **PASS** | `LOCAL_MOCK_E2E=PASS RUN_ID=4efbcd29 CHARTS=8` (health, secret-free settings, `.md` upload -> `DRAFT` -> `submit_for_review` -> `verify` -> `publish` -> `reindex`, fast-track run, pin/reopen, `region_breakdown` + `channel_performance` + `aov_status=UNSUPPORTED`) |
| Production Data Integrity | Read-only check against `config/pipeline.json` & `data/` | **PASS** | `rag_v2_enabled=False`, `brand_knowledge=43` (`good_reports=None`, `marketing_knowledge_v2=None`), `sales=35876`, `bm25_index_v2.json=False`, `knowledge_lifecycle.db=False`, `memory.db=True`, `.env=True` |

---

## 4. Known Limitations & Next Gate
- Live LLM provider calls and browser Playwright UI clicks were not executed in this milestone (out of scope; verified via deterministic Mock Mode + isolated FastAPI `TestClient` + Vite production build).
- `rag_v2_enabled` remains `False` in `config/pipeline.json` per safety constraint until Milestone 9 / operator activation.
