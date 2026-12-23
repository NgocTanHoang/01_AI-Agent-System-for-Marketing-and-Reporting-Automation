# PHASE 2 — MILESTONE 3 TEST REPORT (POST-REMEDIATION)

**Ngày thực hiện:** 2026-12-03  
**Môi trường thực thi:** `.\venv\Scripts\python.exe` (Python `3.11.9`, `pytest 9.0.3`) — toàn bộ test sử dụng `tmp_path` biệt lập, `ENABLE_MOCK_LLM=true`, không gọi Live LLM, không dùng Docker.  
**Coverage:** `NOT EXECUTED` (`pytest_cov: False`, `coverage: False` — không cài package mới).

---

## 1. Tổng hợp kết quả các Verification Gates

| Gate | Lệnh thực thi | Kết quả quan sát | Exit Code |
|---|---|---|---|
| Python `compileall` | `.\venv\Scripts\python.exe -m compileall -q src app.py main.py` | Sạch lỗi cú pháp/biên dịch | `0` |
| Targeted M3 Suite (`5` files) | `.\venv\Scripts\python.exe -m pytest tests/unit/test_rag_citations.py tests/unit/test_rag_abstention.py tests/unit/test_rag_lifecycle.py tests/unit/test_rag_index_sync.py tests/integration/test_rag_milestone3_e2e.py -v` | `20 passed, 15 warnings in 8.92s` | `0` |
| Full Pytest Suite | `.\venv\Scripts\python.exe -m pytest -q` | `138 passed, 42 warnings in 71.64s` | `0` |
| Adversarial Probes (`DEF-01`..`DEF-09`) | Inline script trên `tempfile.TemporaryDirectory` | `ALL_ADVERSARIAL_PROBES_PASSED` | `0` |
| Frontend ESLint | `cd frontend; npm run lint` | `ESLINT_EXIT=0` | `0` |
| Frontend Vite Build | `cd frontend; npm run build` | `✓ built in 4.16s` (`1795 modules transformed`), `BUILD_EXIT=0` | `0` |

---

## 2. Danh sách Test Hồi quy & Tích hợp mới

1. **`tests/unit/test_rag_lifecycle.py`:**
   - `test_def01_draft_update_preserves_published_version_and_failed_publish`
   - `test_def03_atomic_lifecycle_and_outbox_rollback_and_retry`
   - `test_def02_secret_redaction_across_all_audit_and_sync_paths`
   - `test_def04_sqlite_foreign_key_enforcement_and_no_cascade_delete`
   - `test_def07_llm_quarantine_invariant_blocks_all_bypass_paths_and_supports_derivative_lineage`
   - `test_def09_duplicate_policy_idempotency_metadata_revision_and_concurrency`
2. **`tests/unit/test_rag_index_sync.py`:**
   - `test_def01_draft_update_keeps_v1_authorized_and_no_false_drift`
3. **`tests/unit/test_rag_abstention.py`:**
   - `test_def05_unsupported_metrics_cpa_cac_true_profit_roas_and_temporal_scope_conflicts`
4. **`tests/unit/test_rag_citations.py`:**
   - `test_def06_negation_contradictions_mismatches_and_structural_rejection`
5. **`tests/integration/test_rag_milestone3_e2e.py`:**
   - `test_def08_per_claim_evidence_selection_and_full_chain_failure_recovery` (kiểm tra chuỗi đầy đủ `Lifecycle -> SQLite Transaction -> Redacted Audit Log + Atomic Outbox -> Dense Index + BM25 -> Authorized Retrieval -> Citation Validation -> Abstention Evaluation`, kèm failure injection BM25 và `reconcile_indexes` / `rebuild_indexes`).

---

## 3. Bảo toàn test cũ & Tương thích ngược

- Không có bất kỳ assertion nào của 128 test trước đó bị xóa hoặc làm suy yếu.
- Lỗi tương thích phát hiện trong lần chạy full suite đầu tiên ở `tests/integration/test_milestone0_integration_closure.py::test_m0_metric_consistency_and_legacy_agent_status_compat` (yêu cầu `"Bearer <token>"` redact thành `"[REDACTED]"`) đã được xử lý triệt để trong `src/core/utils/redaction.py`, và lần chạy lại sau chỉnh sửa cuối cùng đạt `138 passed` (`EXIT 0`).
