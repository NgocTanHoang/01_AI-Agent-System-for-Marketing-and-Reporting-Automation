# PHASE 2 — MILESTONE 3 REMEDIATION REPORT

**Dự án:** AI Marketing Intelligence Platform (*General Marketing Intelligence Platform*)  
**Tham chiếu kiểm toán:** `docs/PHASE_2_MILESTONE_3_CLOSURE_AUDIT.md` (`NOT_APPROVED`)  
**Kế hoạch thực hiện:** `docs/PHASE_2_MILESTONE_3_REMEDIATION_PLAN.md`  
**Trạng thái cuối cùng:** **`REMEDIATION_COMPLETE`** *(Sẵn sàng cho đợt Closure Audit lần hai)*

---

## 1. Tóm tắt điều hành (Executive Summary)

Toàn bộ **9 defect (`DEF-01` – `DEF-09`)** ghi nhận trong báo cáo kiểm toán Milestone 3 đã được khắc phục tận gốc theo đúng 5 giai đoạn đã phê duyệt, giữ nguyên `rag_v2_enabled = False`, bảo toàn 100% RAG v1 (`brand_knowledge = 43` chunks, `good_reports = None`) và không sửa/xóa bất kỳ assertion nào của 128 test trước đó:
- **Backend (`compileall`):** `EXIT 0`
- **Targeted M3 Tests (`5` files):** `20 passed` (`EXIT 0`)
- **Full Pytest Suite:** `138 passed, 42 warnings in 71.64s` (`EXIT 0`)
- **Frontend ESLint & Vite Build:** `ESLINT_EXIT=0`, `BUILD_EXIT=0` (`✓ built in 4.16s`, `1795 modules transformed`)
- **Adversarial Probes (`DEF-01`..`DEF-09`):** `ALL_ADVERSARIAL_PROBES_PASSED` (`EXIT 0`)
- **Coverage:** `NOT EXECUTED` (`pytest_cov` / `coverage` chưa cài đặt; không tự ý cài thêm package)

---

## 2. Chi tiết khắc phục từng Defect (`DEF-01` – `DEF-09`)

| ID | Mức độ | Root Cause | Files / Functions đã sửa | Giải pháp đã áp dụng | Test hồi quy tương ứng |
|---|---|---|---|---|---|
| **DEF-01** | **HIGH** | `update_source()` ghi đè `knowledge_sources.lifecycle_status='DRAFT'`; `list_published_chunks()`, `build_chunk_lookup()` và `filter_authorized_hits()` kiểm tra `s.lifecycle_status` thay vì trạng thái version đang publish. | `src/rag/lifecycle_store.py` (`list_published_chunks`, `build_chunk_lookup`, `list_pending_draft_sources`), `src/rag/lifecycle.py` (`update_source`, `_transition`), `src/rag/index_sync.py` (`DriftReport`, `detect_drift`, `filter_authorized_hits`) | Tách biệt trạng thái làm việc của `active_version` khỏi `knowledge_versions.lifecycle_status` và `published_version`. Draft `v1.1.0` giữ nguyên `v1.0.0` ở `PUBLISHED`; `publish_source()` thành công mới chuyển `v1.0.0 -> DEPRECATED` và `v1.1.0 -> PUBLISHED`. `DriftReport` bổ sung `pending_draft_sources` và `published_version_changes`. | `test_def01_draft_update_preserves_published_version_and_failed_publish`, `test_def01_draft_update_keeps_v1_authorized_and_no_false_drift` |
| **DEF-02** | **HIGH** | `_SECRET_TEXT_PATTERNS` chỉ bắt `nvapi-`, `gsk_`, `sk-or-`, `Bearer `, bỏ sót `Basic`, `password=`, `api_key=sk-proj-...`, `secret=`, `token=`. | `src/core/utils/redaction.py` (mới), `src/core/utils/state_manager.py` (re-export), `src/rag/lifecycle_store.py`, `src/rag/lifecycle.py`, `src/rag/index_sync.py` | Tập trung hóa `redact_sensitive_text()` xử lý Bearer, Basic, `password`/`passwd`/`pwd`, `api_key`/`apikey`/`api-key`, `secret`, `access_token`, `refresh_token`, `token`, `sk-...`, `sk-proj-...`, `nvapi-`, `gsk_`, `sk-or-` ở mọi vị trí và bảo toàn ngữ cảnh không nhạy cảm; áp dụng cho mọi điểm ghi audit log, version reason, actor và sync error. | `test_def02_secret_redaction_across_all_audit_and_sync_paths` |
| **DEF-03** | **MEDIUM** | `_transition()` commit SQLite trước khi `synchronizer.sync_source()` tạo outbox `PENDING` trên kết nối khác. | `src/rag/lifecycle_store.py` (`transaction`, `get_pending_sync_record`, `upsert_sync_record`), `src/rag/lifecycle.py` (`_transition`, `_write_outbox_in_tx`), `src/rag/index_sync.py` (`sync_source`) | Gom cập nhật lifecycle + audit log + outbox `PENDING` vào cùng một transaction `BEGIN IMMEDIATE`. Sau commit mới đồng bộ Dense/BM25 bằng `sync_id` đã tạo; hỗ trợ `idempotency_key` chống trùng event khi retry. | `test_def03_atomic_lifecycle_and_outbox_rollback_and_retry` |
| **DEF-04** | **MEDIUM** | `_connect()` bật `WAL` nhưng thiếu `PRAGMA foreign_keys = ON`; bảng `knowledge_audit_logs` và `index_sync_records` thiếu `FOREIGN KEY`. | `src/rag/lifecycle_store.py` (`_configure_connection`, `_connect`, `transaction`, `_init_schema`, `_ensure_foreign_keys_on_existing_tables`, `check_foreign_keys_enabled`, `check_orphan_records`) | Bật và xác minh `PRAGMA foreign_keys = ON` (`== 1`) trên mọi connection. Bổ sung `FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id)` không dùng `ON DELETE CASCADE`; có kiểm tra orphan an toàn trước khi nâng cấp bảng cũ. | `test_def04_sqlite_foreign_key_enforcement_and_no_cascade_delete` |
| **DEF-05** | **MEDIUM** | `_UNSUPPORTED_METRIC_TERMS` thiếu `cpa`/`cac`/`true profit`/verified ROAS; `_detect_conflicts()` bỏ qua bối cảnh thời gian, thị trường, kênh và định nghĩa metric. | `src/rag/abstention.py` (`_UNSUPPORTED_METRIC_PATTERNS`, `_ROAS_UNSUPPORTED_RE`, `_extract_conflict_context`, `_detect_conflicts`, `evaluate`) | Dùng word-boundary regex kết hợp `MarketingDomainIntelligenceLayer.get_metric_availability()` cho CPA, CAC, true profit, AOV, CTR, CPC, verified ROAS; bổ sung `_extract_conflict_context()` để không báo xung đột giả giữa các kỳ (`Q1 2025` vs `Q1 2026`), thị trường, kênh hoặc định nghĩa metric khác nhau. | `test_def05_unsupported_metrics_cpa_cac_true_profit_roas_and_temporal_scope_conflicts` |
| **DEF-06** | **MEDIUM** | `_claim_supported_by_text()` dùng token overlap đơn giản nên chấp nhận claim phủ định; `validate()` không chặn `source_id="unknown"` / `retrieval_method=""`. | `src/rag/citations.py` (`ClaimRecord`, `CitationValidator._validate_structure`, `_validate_evidence_integrity`, `_check_deterministic_contradictions`, `evaluate_claim_grounding`) | Tách 4 lớp: (1) Structural validation, (2) Evidence integrity, (3) Deterministic contradiction checks (negation, polarity, numeric, time-period, entity), (4) Deterministic grounding confidence (`supported` / `unverified` / `contradicted`). | `test_def06_negation_contradictions_mismatches_and_structural_rejection` |
| **DEF-07** | **MEDIUM** | `ALLOWED_TRANSITIONS` và `restore_source()` cho phép `LLM_GENERATED` đi qua `QUARANTINED -> ARCHIVED -> restore_source() -> DRAFT -> PENDING_REVIEW`. | `src/rag/lifecycle_store.py` (`KnowledgeSourceRecord`), `src/rag/lifecycle.py` (`ALLOWED_TRANSITIONS`, `_enforce_quarantine_invariant`, `restore_source`, `restore_version`, `create_human_verified_derivative`), `src/rag/service.py` | Áp dụng `_enforce_quarantine_invariant` trên mọi method transition/restore: nguồn `LLM_GENERATED` luôn giữ nguyên provenance bất biến ở `QUARANTINED`/`ARCHIVED`/`REJECTED`. `restore_source()` và `restore_version()` khôi phục về `QUARANTINED`. Bổ sung `create_human_verified_derivative()` tạo nguồn mới ở `PENDING_REVIEW` kèm lineage và audit trail. | `test_def07_llm_quarantine_invariant_blocks_all_bypass_paths_and_supports_derivative_lineage` |
| **DEF-08** | **LOW** | `query_grounded()` gán toàn bộ `citations` cho mọi claim hoặc fallback về `supporting_evidence[0]` khi `claims=None`. | `src/rag/service.py` (`_decompose_claims`, `_select_candidate_citations`, `query_grounded`) | Tuyển chọn citation riêng cho từng claim bằng `CitationValidator.evaluate_claim_grounding()`. Khi `claims=None`, phân rã từ `answer_text` hoặc tạo claim tương ứng từng chunk bằng chứng đã xác thực. Giữ decoupled khỏi `CorePipelineService`/`app.py` với `rag_v2_enabled=False`. | `test_def08_per_claim_evidence_selection_and_full_chain_failure_recovery` |
| **DEF-09** | **LOW** | `update_source()` thiếu `idempotency_key`, thiếu kiểm tra trùng `chunk_id`/hash và thực hiện trên nhiều connection tách rời. | `src/rag/lifecycle_store.py` (cột/index `idempotency_key`), `src/rag/lifecycle.py` (`DuplicateContentError`, `_validate_chunks_within_version`, `create_source`, `update_source`, `restore_version`), `src/rag/__init__.py` | Bọc `create_source()`/`update_source()` trong 1 `BEGIN IMMEDIATE` transaction; chặn trùng `chunk_id` và trùng hash trong cùng version (trừ `allow_duplicate_chunks=True`); hỗ trợ `metadata_revision=True`, `allow_duplicate_content=True` cho `restore_version()`, `expected_active_version` và `idempotency_key`. | `test_def09_duplicate_policy_idempotency_metadata_revision_and_concurrency` |

---

## 3. Tính toàn vẹn dữ liệu & Schema Migration (Before vs After)

| Thành phần kiểm tra | Trước Remediation | Sau Remediation | Kết luận |
|---|---|---|---|
| `data/raw/marketing_intelligence.db` | `5,627,904 bytes`, `mtime=1796248699` | `5,627,904 bytes`, `mtime=1796248699` | Nguyên vẹn |
| `data/memory.db` | `258,048 bytes`, `mtime=1796250836` | `258,048 bytes`, `mtime=1796250836` | Nguyên vẹn |
| `data/knowledge_lifecycle.db` | Không tồn tại (`False`) | Không tồn tại (`False`) | Nguyên vẹn (chỉ test trên `tmp_path`) |
| `.env` (SHA-256) | `e879f7a092f083f948ea1ba4274bccfe63e50d66f132bc05bed96b60f47249c6` | `e879f7a092f083f948ea1ba4274bccfe63e50d66f132bc05bed96b60f47249c6` | Nguyên vẹn |
| `rag_v2_enabled` | `False` | `False` | Bảo toàn |
| ChromaDB `brand_knowledge` | `43` chunks | `43` chunks | Bảo toàn |
| ChromaDB `good_reports` | `None` | `None` | Bảo toàn |

- **Migration đã thực hiện:** Additive schema trên `CanonicalKnowledgeStore._init_schema()`: bổ sung `derived_from_source_id`, `derived_from_version`, `human_review_evidence_ref` cho `knowledge_sources`; `idempotency_key` + unique partial index cho `knowledge_versions` và `index_sync_records`; kiểm tra `FOREIGN KEY` không dùng `ON DELETE CASCADE` (chỉ tạo lại bảng trong transaction nếu bảng cũ chưa có FK và có `0` orphan rows).

---

## 4. Ghi chú kiến trúc, Technical Debt & Giới hạn chưa xác minh

- **Lý do chưa nối `KnowledgeRAGService` vào `CorePipelineService`/`app.py` (`DEF-08`):** Hệ thống hiện chưa có Authentication/RBAC (thuộc Phase 5), `rag_v2_enabled` đang mặc định `False`, và `data/knowledge_lifecycle.db` chưa được nạp dữ liệu sản xuất. Điểm nối an toàn khuyến nghị cho Phase 3 là đặt một adapter có điều kiện sau `rag_v2_enabled` bên trong `ToolRegistry` / `MarketingRouterAgent` để thay thế hoặc bổ trợ `vector_search` mà không làm thay đổi hành vi RAG v1 mặc định.
- **Technical Debt / Giới hạn:**
  - Bộ kiểm tra phủ định và mâu thuẫn trong `CitationValidator` (`DEF-06`) sử dụng phân tích deterministic (từ khóa phủ định EN/VI, polarity, số liệu, mốc thời gian, thực thể) — chưa bao gồm mô hình NLI/LLM ngữ nghĩa đầy đủ (nhằm bảo đảm deterministic, không gọi Live LLM và không cài thêm dependency nặng).
  - Độ phủ mã nguồn (coverage): `NOT EXECUTED` do `pytest_cov` và `coverage` không có sẵn trong `venv`.
- **Thay đổi ngoài phạm vi:** Không có.
