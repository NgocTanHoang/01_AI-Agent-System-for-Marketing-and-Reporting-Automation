# Phase 4 — Milestone 9 Closure Report (Security, Reliability, Observability, Performance & UAT)

**Date:** 2026-12-03  
**Scope:** Milestone 9 (M9.1–M9.7)  
**Status:** **COMPLETE & VERIFIED** (`198/198 pytest PASS`, `compileall` PASS, `eslint` 0 errors, `vite build` PASS, `14/14 UAT PASS`, `PRODUCTION_DATA_INTEGRITY=PASS`)

---

## 1. Security Audit Report (OWASP Top 10 for LLM Applications 2026 & Web Security)

| Category | Threat / Attack Surface | Control Implemented | Verification |
|---|---|---|---|
| **LLM01 / LLM09** Indirect Prompt Injection & Untrusted Data | Malicious instructions or chat delimiters (`<|im_start|>`, `[INST]`, `ignore previous instructions`, `reveal system prompt`) embedded in retrieved RAG documents or uploads | Created [sanitization.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/sanitization.py) (`detect_prompt_injection`, `sanitize_untrusted_text`, `wrap_untrusted_context`); wired into [context_budget.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/context_budget.py), [processing.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/processing.py), and [agents.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/agents.py) (`<<<BEGIN_UNTRUSTED_DATA>>>` boundaries + system prompt security rule) | **PASS** (`test_indirect_prompt_injection_neutralized_and_wrapped`) |
| **LLM02 / LLM03** SQL & Upload Injection | Destructive SQL (`DROP`, `DELETE`, `PRAGMA`, `ATTACH`, `--`, `/* */`, `;` multi-statement, `INTO OUTFILE`) and malicious uploads (`.exe`, `../`, spoofed `MZ` headers in `.md`, invalid ZIP in `.docx`, `>10 MB`) | Hardened `BLOCKED_QUERY_PATTERNS` in [repository.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/repository.py); added `_validate_upload_content()` magic-header check in [knowledge_routes.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/api/knowledge_routes.py) | **PASS** (`test_sql_injection_and_destructive_queries_blocked`, `test_upload_security_rejects_...`) |
| **LLM02 / Web XSS** Output Handling | Script/event-handler/URL-scheme XSS via rendered Markdown reports or assistant chat messages | Created zero-dependency DOM sanitizer [sanitizeHtml.js](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/frontend/src/utils/sanitizeHtml.js); applied in [App.jsx](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/frontend/src/App.jsx) and [Reports.jsx](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/frontend/src/pages/Reports.jsx) | **PASS** (`eslint` 0 errors + `vite build` PASS) |
| **LLM06** Sensitive Info Disclosure | Raw API keys, system prompts, or stack traces leaking via REST, SSE, or JSONL traces | Secret-free `/api/settings` (`api_key_configured` boolean), `_sanitize_sse_payload()` in [app.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/app.py), global `@app.exception_handler(Exception)` with `sanitize_error_detail()`, and `redact_sensitive_text()` in `JSONLTraceLogger` | **PASS** (`test_secret_and_prompt_redaction_across_rest_and_sse`) |
| **LLM08 / DoS** Unbounded Consumption & CORS | Oversized `user_query`, endpoint flooding on `/api/run-pipeline` / `/api/knowledge/upload` / `/api/knowledge/reindex`, wildcard CORS | `user_query` `max_length=4000` in [schemas.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/schemas.py); `SlidingWindowRateLimiter` in [security.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/api/security.py) (`HTTP 429` + `Retry-After`); strict localhost CORS default in `app.py` | **PASS** (`test_user_query_length_limit_and_rate_limiter`) |

---

## 2. Reliability & Backup/Restore Report
Implemented in [reliability.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/reliability.py) and verified in [test_observability_and_reliability.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/tests/unit/test_observability_and_reliability.py):
- **SQLite Integrity Checks (`check_sqlite_integrity`):** Runs `PRAGMA integrity_check` and `PRAGMA foreign_key_check` with `PRAGMA foreign_keys = ON`.
- **Checksummed Backup & Atomic Restore (`create_backup_snapshot`, `restore_backup_snapshot`):** Uses SQLite online `Connection.backup()` API, writes SHA-256 checksums for every file/directory entry into `manifest.json`, verifies **all** checksums before modifying any restore target (aborting with `ValueError` on tampering), and validates post-restore SQLite integrity.
- **RAG Storage Consistency & Failed Ingestion Isolation:** `verify_rag_storage_consistency()` validates SQLite integrity alongside BM25 `corpus_fingerprint` and document count. Rejected/corrupted uploads return `HTTP 400` without mutating existing lifecycle records.
- **SSE Stream Lifecycle:** Verified `/api/stream/pipeline-status` emits sanitized JSON frames and terminates cleanly upon `COMPLETED`.

---

## 3. Performance Baseline Report
Measured via [run_baseline.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/benchmarks/performance/run_baseline.py) on isolated `tmp_path` (`ENABLE_MOCK_LLM=true`, `Python 3.11.9`, Windows 10) and saved to [m9_baseline.json](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/benchmarks/performance/m9_baseline.json):

| Workload | Measured Metric | Result | Proposed Local/Single-Server SLO |
|---|---|---|---|
| `GET /api/health` (10 reqs) | `p50 / p95 / max` | `6.89 ms / 26.87 ms / 26.87 ms` | `p95 <= 100 ms` |
| `GET /api/settings` (10 reqs) | `p50 / p95 / max` | `2.24 ms / 3.54 ms / 3.54 ms` | `p95 <= 50 ms` |
| `GET /api/runs` (10 reqs) | `p50 / p95 / max` | `6.05 ms / 21.80 ms / 21.80 ms` | `p95 <= 100 ms` |
| `GET /api/dashboard-data` (10 reqs) | `p50 / p95 / max` | `4.14 ms / 5.25 ms / 5.25 ms` | `p95 <= 50 ms` |
| RAG v2 Hybrid Retrieval (15 queries) | `p50 / p95 / max` | `24.18 ms / 44.85 ms / 44.85 ms` | `p95 <= 150 ms` |
| Pipeline Mock Mode (`fast` / `full`) | Wall-clock duration | `1,683.5 ms` (cold init) / `1,366.94 ms` (warm 6-agent) | Mock `<= 5s`; Live LLM `<= 45s` |
| Memory Footprint (`tracemalloc`) | Peak allocation | `40.76 MB` | `<= 256 MB` delta per run |
| Large File Ingestion | 2,000-row CSV / 50 KB MD | `64.37 ms` (134 chunks) / `57.52 ms` (450 chunks) | `<= 2,000 ms` |

---

## 4. Observability Report
Implemented in [tracer.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/observability/tracer.py) and wired into [app.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/app.py) (`X-Request-ID` middleware) + [pipeline.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/pipeline.py) (`JSONLTraceLogger` rotating at 5 MB):

```json
{
  "timestamp": "2026-12-03T12:39:00+00:00",
  "request_id": "req-abc-123",
  "run_id": "run001",
  "trace_id": "a1b2c3d4e5f60718",
  "status": "COMPLETED",
  "user_query": "Doanh thu theo khu vuc Bearer [REDACTED]",
  "route": "sql",
  "analysis_mode": "fast",
  "data_source": "auto",
  "agent_execution_trace": [{"name": "Data Analyst Agent", "status": "completed", "latency_ms": 12}],
  "tool_execution_trace": [{"tool_name": "compute_metrics", "ok": true, "latency_ms": 5}],
  "knowledge_ids_used": ["src_brand_01", "metric.asp"],
  "error_classification": null,
  "latency_ms": 42,
  "usage_metrics": {"estimated_total": 250},
  "cost_estimate_usd": 0.0
}
```

---

## 5. Full Regression Report

| Gate | Command | Status | Scope & Notes |
|---|---|---|---|
| Python Bytecode Compile | `.\venv\Scripts\python.exe -m compileall -q app.py main.py src tests benchmarks` | **PASS** | Exit code `0` |
| Full Pytest Suite | `.\venv\Scripts\python.exe -m pytest -q` | **PASS** | `198 passed, 196 warnings in 170.11s` (167 prior + 13 Security + 4 Observability/Reliability + 14 UAT) |
| Frontend ESLint | `npm run lint` (in `frontend/`) | **PASS** | `0` errors, `0` warnings |
| Frontend Production Build | `npm run build` (in `frontend/`) | **PASS** | `1801 modules transformed`, built in `4.58s` |
| Performance Baseline | `.\venv\Scripts\python.exe benchmarks/performance/run_baseline.py` | **PASS** | Exit code `0`, generated `benchmarks/performance/m9_baseline.json` |
| Production Data Integrity | Read-only check on `config/pipeline.json` & `data/` | **PASS** | `rag_v2_enabled=False`, `brand_knowledge=43`, `sales=35876`, `bm25_exists=False`, `lifecycle_db=False`, `memory_db=True`, `env=True`, `trace_files=0` |
| Live External LLM / Browser UI | N/A | **SKIPPED** | Out of scope per Mock Mode & zero-live-API constraint |

---

## 6. 14-Scenario UAT Matrix (`tests/integration/test_uat_14_scenarios.py` — 14/14 PASS)

| # | Scenario | Test Function | Status |
|---|---|---|---|
| 1 | Hỏi khái niệm Marketing | `test_uat_01_marketing_concept` | **PASS** |
| 2 | Chọn framework & chống áp dụng máy móc | `test_uat_02_framework_selection_and_anti_mechanical` | **PASS** |
| 3 | Phân tích dữ liệu bán hàng (5 vùng, ASP) | `test_uat_03_sales_analysis_5_regions_and_asp` | **PASS** |
| 4 | Phân tích chiến dịch (8 kênh, Proxy labels) | `test_uat_04_campaign_analysis_8_channels_and_proxy` | **PASS** |
| 5 | Tính metric deterministic (ASP vs AOV/CTR/CPC `UNSUPPORTED`) | `test_uat_05_deterministic_metrics_asp_vs_aov_unsupported` | **PASS** |
| 6 | Research đối thủ (`competitor_products`) | `test_uat_06_competitor_research` | **PASS** |
| 7 | Phân tích sản phẩm (`product_matrix`, hero/risk SKUs) | `test_uat_07_product_analysis` | **PASS** |
| 8 | Yêu cầu benchmark (guardrail & abstention context) | `test_uat_08_benchmark_query_with_context_guardrail` | **PASS** |
| 9 | Phân tích khi dữ liệu thiếu (Abstention / missing info) | `test_uat_09_missing_data_abstention` | **PASS** |
| 10 | Tạo report có citation (`## Verified Evidence & Citations`) | `test_uat_10_report_with_citations_section` | **PASS** |
| 11 | Upload tài liệu mới qua `/api/knowledge/upload` | `test_uat_11_upload_new_document_via_api` | **PASS** |
| 12 | Cập nhật knowledge (`verify` -> `publish` -> `reindex`) & truy xuất mới | `test_uat_12_update_knowledge_publish_reindex_and_retrieve` | **PASS** |
| 13 | Khôi phục lịch sử chạy (`/api/runs`, pin, reopen) | `test_uat_13_run_history_pin_and_reopen` | **PASS** |
| 14 | Xử lý provider/backend failure (bounded degradation, không bịa citation) | `test_uat_14_provider_backend_failure_bounded_degradation` | **PASS** |
