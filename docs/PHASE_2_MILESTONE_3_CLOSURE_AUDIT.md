# PHASE 2 — MILESTONE 3 CLOSURE AUDIT REPORT
## READ-ONLY TECHNICAL VERIFICATION & ACCEPTANCE REVIEW

**Dự án:** AI Marketing Intelligence Platform *(General Marketing Intelligence Platform)*  
**Milestone kiểm toán:** Phase 2 — Milestone 3: Citations, Abstention & Knowledge Lifecycle  
**Chính sách thực hiện:** Read-only audit — không sửa source code (`src/`, `app.py`, `main.py`, `frontend/`), không sửa tests (`tests/`), không sửa config (`config/`, `.env`), không sửa dữ liệu (`data/`).  
**Kết luận phê duyệt:** **`NOT_APPROVED`** *(Chưa đạt điều kiện nghiệm thu do tồn tại 2 defect mức độ **HIGH**: `DEF-01` và `DEF-02`)*.

---

## 1. Executive Summary

Kiểm toán độc lập đối với Milestone 3 (`src/rag/citations.py`, `src/rag/abstention.py`, `src/rag/lifecycle_store.py`, `src/rag/lifecycle.py`, `src/rag/index_sync.py`, `src/rag/service.py`) cho thấy toàn bộ 128 bài kiểm thử hiện có (`10` test Milestone 3 và `118` test nền tảng/Milestone 0–2) đều vượt qua (`128 passed`), `compileall` và `frontend` lint/build đều sạch lỗi, đồng thời RAG v1 (`rag_v2_enabled = False`, collection `brand_knowledge` với `43` chunks) được bảo toàn nguyên vẹn.

Tuy nhiên, kiểm tra mã nguồn trực tiếp và các phép thử đối kháng (adversarial probes) trong thư mục tạm độc lập đã phát hiện **2 defect mức độ HIGH (`DEF-01`, `DEF-02`)**, **5 defect mức độ MEDIUM (`DEF-03`..`DEF-07`)**, và **2 defect mức độ LOW (`DEF-08`, `DEF-09`)**:
- **`DEF-01` (HIGH):** Khi cập nhật một nguồn đã `PUBLISHED` (`v1.0.0`) lên phiên bản nháp mới (`v1.1.0` ở trạng thái `DRAFT`), `update_source()` ghi đè `knowledge_sources.lifecycle_status = 'DRAFT'`. Hệ quả là `list_published_chunks()` trả về `0` chunk, `filter_authorized_hits()` chặn toàn bộ hit của phiên bản `v1.0.0` đang xuất bản, và `detect_drift()` báo `is_drifted = True` ngay lập tức — làm sập tri thức đang phục vụ trong lúc biên tập bản nháp.
- **`DEF-02` (HIGH):** `CanonicalKnowledgeStore.append_audit_log()` phụ thuộc vào `redact_sensitive_text()`, vốn chỉ che các mẫu `nvapi-`, `gsk_`, `sk-or-`, `Bearer `. Các thông tin nhạy cảm dạng `Authorization: Basic ...`, `password=...`, `api_key=sk-proj-...` bị ghi nguyên văn vào bảng SQLite `knowledge_audit_logs.reason`.

Theo tiêu chí nghiệm thu nghiêm ngặt (không tồn tại defect mức `CRITICAL` hoặc `HIGH`), Milestone 3 **KHÔNG ĐƯỢC PHÊ DUYỆT (`NOT_APPROVED`)** cho đến khi khắc phục xong các defect chặn nghiệm thu.

---

## 2. Kết quả chạy kiểm thử & Công cụ xác minh (Read-Only Verification)

| Hạng mục kiểm tra | Lệnh thực thi | Kết quả quan sát |
|---|---|---|
| Biên dịch Python | `.\venv\Scripts\python.exe -m compileall -q src app.py main.py` | `COMPILEALL_EXIT=0` (PASS) |
| Bộ test Milestone 3 | `.\venv\Scripts\python.exe -m pytest tests/unit/test_rag_citations.py tests/unit/test_rag_abstention.py tests/unit/test_rag_lifecycle.py tests/unit/test_rag_index_sync.py tests/integration/test_rag_milestone3_e2e.py -v` | `10 passed, 8 warnings in 7.34s` (8 unit + 2 integration) |
| Toàn bộ test suite | `.\venv\Scripts\python.exe -m pytest -q` | `128 passed, 35 warnings in 66.79s` (38 file test: 45 unit, 11 integration, 72 top-level) |
| Frontend Lint & Build | `cd frontend; npm run lint; npm run build` | `ESLINT_EXIT=0`, `vite build` `✓ built in 3.65s` (`1795 modules transformed`), `BUILD_EXIT=0` |
| Độ phủ test (Coverage) | Kiểm tra `pytest_cov` / `coverage` | `NOT EXECUTED` (`pytest_cov: False`, `coverage: False` — chưa cài đặt) |
| Kiểm tra ChromaDB v1 | `get_vector_collection_counts()` | `{"brand_knowledge": 43, "good_reports": null}` (bảo toàn) |

---

## 3. Requirement Verification Matrix (M3.1 – M3.5)

| Hạng mục | Thành phần chính | Trạng thái kiểm toán | Ghi chú / Defect liên quan |
|---|---|---|---|
| **M3.1** Evidence-grounded Citations | `src/rag/citations.py` (`CitationRecord`, `ClaimRecord`, `CitationBuilder`, `CitationValidator`, `compute_chunk_content_hash`) | **PARTIAL PASS** | Có cấu trúc provenance và hash, nhưng kiểm chứng claim chỉ dựa trên token overlap (`overlap >= 2 or ratio >= 0.4`), không nhận diện phủ định và không chặn `source_id="unknown"` / `retrieval_method=""` (`DEF-06`). |
| **M3.2** Abstention & Evidence Sufficiency | `src/rag/abstention.py` (`AbstentionStatus`, `AbstentionDecision`, `AbstentionEvaluator`) | **PARTIAL PASS** | Có đủ 7 trạng thái `AbstentionStatus`, phân biệt `AOV` -> `UNSUPPORTED_BY_DATA`, nhưng `_UNSUPPORTED_METRIC_TERMS` thiếu `"cpa"`, `"cac"`, `"true profit"` và `_detect_conflicts()` chưa tách biệt theo thời gian/phạm vi (`DEF-05`). |
| **M3.3** Knowledge Lifecycle Management | `src/rag/lifecycle_store.py`, `src/rag/lifecycle.py` (`CanonicalKnowledgeStore`, `ALLOWED_TRANSITIONS`, `update_source`) | **FAIL** | Lỗi mất tri thức `PUBLISHED` khi tạo bản nháp mới (`DEF-01`), thiếu `PRAGMA foreign_keys = ON` (`DEF-04`), lộ bí mật trong audit log (`DEF-02`), cho phép `LLM_GENERATED` qua vòng `QUARANTINED -> ARCHIVED -> restore_source() -> DRAFT -> PENDING_REVIEW` (`DEF-07`), và thiếu outbox atomicity (`DEF-03`). |
| **M3.4** Dense/BM25 Index Synchronization & Recovery | `src/rag/index_sync.py` (`KnowledgeIndexSynchronizer`, `_PROTECTED_LEGACY_COLLECTIONS`, `detect_drift`, `reconcile`, `rebuild_all`, `filter_authorized_hits`) | **CONDITIONAL PASS** | Cơ chế failure recovery (`reconcile()`, `rebuild_all()`, deterministic `corpus_fingerprint`) hoạt động đúng khi lỗi BM25/Dense; bảo vệ collection legacy. Tuy nhiên bị ảnh hưởng dây chuyền bởi `DEF-01` qua `filter_authorized_hits()` và `list_published_chunks()`. |
| **M3.5** Service Layer Integration | `src/rag/service.py` (`KnowledgeRAGService`, `query_grounded`) | **CONDITIONAL PASS** | Đóng gói sạch ở tầng service với `rag_v2_enabled = False`, nhưng chưa tích hợp vào `CorePipelineService`/`app.py` và khi `claims=None` chỉ gắn `supporting_evidence[0]` không phân rã claim (`DEF-08`). |

---

## 4. Chi tiết kiểm toán theo từng module (M3.1 – M3.5)

### M3.1 — Evidence-grounded Citation System (`src/rag/citations.py`)
- `CitationRecord`, `ClaimRecord`, `CitationBuilder`, `CitationValidator` và `compute_chunk_content_hash()` đã được cài đặt đầy đủ.
- **Vấn đề phát hiện (`DEF-06`):** Hàm `_claim_supported_by_text()` (lines 165-171) chỉ kiểm tra trùng lặp từ khóa đơn giản (`overlap >= 2 or ratio >= 0.4`). Phép thử đối kháng với câu phủ định `"TikTok Galaxy S26 campaign does NOT focus on AI camera."` đối chiếu với bằng chứng khẳng định `"TikTok Galaxy S26 campaign focuses on AI camera."` vẫn trả về `supported=True`. Ngoài ra, `CitationValidator` (lines 173-224) không từ chối citation có `source_id="unknown"` hoặc `retrieval_method=""`.

### M3.2 — Abstention & Evidence Sufficiency (`src/rag/abstention.py`)
- Cài đặt đầy đủ 7 trạng thái `AbstentionStatus`. Với câu hỏi `"What is AOV?"` trên phản hồi rỗng, `AbstentionEvaluator.evaluate()` trả về `"UNSUPPORTED_BY_DATA"`.
- **Vấn đề phát hiện (`DEF-05`):**
  1. `_UNSUPPORTED_METRIC_TERMS` (lines 39-51) thiếu `"cpa"`, `"cac"`, `"true profit"`. Phép thử đối kháng cho thấy `"What is CPA?"` và `"What is true profit?"` trả về `"INSUFFICIENT_EVIDENCE"` thay vì `"UNSUPPORTED_BY_DATA"`.
  2. `_detect_conflicts()` (lines 72-104) không phân biệt khác biệt theo mốc thời gian hoặc phạm vi. Phép thử đối kháng với hai đoạn xu hướng khác quý (`"In Q1 2025 TikTok campaign conversions increased by 15%."` và `"In Q1 2026 TikTok campaign conversions decreased by 10%."`) bị gắn nhãn `"CONFLICTING_EVIDENCE"`.

### M3.3 — Knowledge Lifecycle Management (`src/rag/lifecycle.py`, `src/rag/lifecycle_store.py`)
- `CanonicalKnowledgeStore` định nghĩa 4 bảng SQLite cùng `ALLOWED_TRANSITIONS`.
- **Vấn đề phát hiện:**
  - **`DEF-01` (HIGH):** Trong `src/rag/lifecycle.py` (lines 345-351), `update_source()` thực hiện `SET active_version = ?, lifecycle_status = ?, updated_at = ?` làm ghi đè trạng thái `PUBLISHED` thành `DRAFT`. Do `list_published_chunks()` (`src/rag/lifecycle_store.py` lines 295-305) lọc `WHERE s.lifecycle_status = 'PUBLISHED' AND s.is_deleted = 0 AND s.published_version IS NOT NULL` và `filter_authorized_hits()` (`src/rag/index_sync.py` lines 305-315) kiểm tra `src.lifecycle_status != LifecycleStatus.PUBLISHED`, phép thử đối kháng ghi nhận: trước khi cập nhật `s1` (`v1.0.0`, chunk `c1_v1`), `published_chunks=1`, `detect_drift().is_drifted=False`, `filter_authorized_hits([hit_v1])=1`; ngay sau `update_source('s1', ...)` tạo `v1.1.0`, `a_src.lifecycle_status.value='DRAFT'`, `a_src.published_version='1.0.0'`, nhưng `published_chunks=0`, `detect_drift().is_drifted=True`, `filter_authorized_hits([hit_v1])=0`.
  - **`DEF-02` (HIGH):** `append_audit_log()` (`src/rag/lifecycle_store.py` lines 224-230) gọi `redact_sensitive_text()`, nhưng `_SECRET_TEXT_PATTERNS` (`src/core/utils/state_manager.py` lines 13-18) chỉ bắt `nvapi-`, `gsk_`, `sk-or-`, `Bearer `. Phép thử đối kháng xác nhận `p3_leaked = {"nvapi": false, "bearer": false, "basic": true, "pwd": true, "apikey": true}` — các chuỗi `Authorization: Basic ...`, `password=SuperSecretPass123`, `api_key=sk-proj-9999888877776666` bị lưu nguyên văn vào `knowledge_audit_logs.reason`.
  - **`DEF-03` (MEDIUM):** Outbox record trạng thái `PENDING` được tạo trong `synchronizer.sync_source()` sau khi `_transition()` (`src/rag/lifecycle.py` lines 234-260) đã commit và đóng transaction SQLite, không đảm bảo tính nguyên tử (atomicity).
  - **`DEF-04` (MEDIUM):** `_connect()` (`src/rag/lifecycle_store.py` lines 93-102) bật `PRAGMA journal_mode=WAL` nhưng không bật `PRAGMA foreign_keys=ON`. Phép thử đối kháng xác nhận `PRAGMA foreign_keys` trả về `0`.
  - **`DEF-07` (MEDIUM):** `ALLOWED_TRANSITIONS` và `restore_source()` (`src/rag/lifecycle.py` lines 32-65 & 299-310) cho phép nguồn `LLM_GENERATED` chuyển `QUARANTINED -> ARCHIVED -> restore_source() -> DRAFT -> submit_for_review() -> PENDING_REVIEW` (phép thử đối kháng: `p7_llm_after_restore="DRAFT"`), dù `verify_source()` vẫn chặn bằng `LifecyclePolicyError`.
  - **`DEF-09` (LOW):** `update_source()` (`src/rag/lifecycle.py` lines 312-360) không từ chối bộ chunk trùng lặp hash y hệt phiên bản cũ và thực hiện đọc/ghi trên các kết nối tách rời.

### M3.4 — Index Synchronization & Recovery (`src/rag/index_sync.py`)
- Phép thử đối kháng tiêm lỗi `OSError('Disk full BM25')` vào `_save_bm25` cho thấy hệ thống ghi nhận sync status `{"dense_status": "SYNCED", "bm25_status": "FAILED", "overall_status": "DRIFTED", "error_message": "bm25: Disk full BM25"}`.
- Sau khi khôi phục `_save_bm25`, `reconcile()` đưa trạng thái về `SYNCED`; chạy lặp lại `reconcile()` giữ nguyên `corpus_fingerprint` (`retry_fp_same=True`). Xóa file `b6.json` và chạy `rebuild_all()` cũng tái tạo `corpus_fingerprint` giống hệt (`rebuild_fp_same=True`, `rebuild_drifted=False`).

### M3.5 — Service Layer Integration & Feature Flag (`src/rag/service.py`, `src/config.py`)
- `src/config.py` (line 129) giữ `"rag_v2_enabled": False`, bảo đảm không ảnh hưởng luồng RAG v1 mặc định.
- **Vấn đề phát hiện (`DEF-08` LOW):** `KnowledgeRAGService` (`src/rag/service.py` lines 71-145) mới dừng ở tầng service độc lập (chưa được `CorePipelineService` hay `app.py` gọi vào luồng thực thi chính), và khi `claims=None`, `query_grounded()` trả về `supporting_evidence[0]` mà không phân rã từng claim.

---

## 5. Feature Flag, RAG v1 Regression, Security & Test Quality

- **Feature Flag & RAG v1 Regression:** An toàn. `rag_v2_enabled` mặc định `False`; collection `brand_knowledge` giữ nguyên `43` chunks; toàn bộ `128` test của hệ thống đều pass.
- **Security & Data Integrity:** **Không đạt** do `DEF-02` (rò rỉ `Basic`, `password=`, `api_key=` vào `knowledge_audit_logs`) và `DEF-04` (`PRAGMA foreign_keys = 0`).
- **Test Quality Assessment:** `10` bài test của M3 (`8` unit + `2` integration) kiểm tra tốt các happy-path và một số kịch bản recovery cơ bản, nhưng thiếu các bài test đối kháng cho: cập nhật bản nháp trên nguồn đang `PUBLISHED`, lọc bí mật đa định dạng trong audit log, câu phủ định trong `CitationValidator`, xu hướng khác mốc thời gian trong `AbstentionEvaluator`, và `PRAGMA foreign_keys = ON`.

---

## 6. Defect Register

| ID | Mức độ | Vị trí mã nguồn | Mô tả & Bằng chứng xác minh |
|---|---|---|---|
| **DEF-01** | **HIGH** | `src/rag/lifecycle.py#L345-L351`, `src/rag/lifecycle_store.py#L295-L305`, `src/rag/index_sync.py#L305-L315` | `update_source()` ghi đè `lifecycle_status='DRAFT'` làm `list_published_chunks()` trả về `0`, `filter_authorized_hits()` chặn hit `v1.0.0` (`0`), và `detect_drift().is_drifted=True` ngay khi tạo draft `v1.1.0`. |
| **DEF-02** | **HIGH** | `src/core/utils/state_manager.py#L13-L18`, `src/rag/lifecycle_store.py#L224-L230` | `_SECRET_TEXT_PATTERNS` thiếu `Basic `, `password=`, `api_key=`, `secret=`, `token=`, `sk-...`; `append_audit_log()` lưu nguyên văn secret vào `knowledge_audit_logs.reason` (`basic=true, pwd=true, apikey=true`). |
| **DEF-03** | **MEDIUM** | `src/rag/lifecycle.py#L234-L260` | Outbox `PENDING` được tạo trong `synchronizer.sync_source()` sau khi `_transition()` đã commit transaction SQLite (thiếu atomicity). |
| **DEF-04** | **MEDIUM** | `src/rag/lifecycle_store.py#L93-L102` | `_connect()` không bật `PRAGMA foreign_keys=ON` (`PRAGMA foreign_keys` trả về `0`). |
| **DEF-05** | **MEDIUM** | `src/rag/abstention.py#L39-L51`, `L72-L104` | `_UNSUPPORTED_METRIC_TERMS` thiếu `"cpa"`, `"cac"`, `"true profit"` (`"What is CPA?"` / `"What is true profit?"` trả `INSUFFICIENT_EVIDENCE` thay vì `UNSUPPORTED_BY_DATA`); `_detect_conflicts()` gắn `CONFLICTING_EVIDENCE` cho dữ liệu khác quý (`Q1 2025` vs `Q1 2026`). |
| **DEF-06** | **MEDIUM** | `src/rag/citations.py#L165-L224` | `_claim_supported_by_text()` dùng token overlap đơn thuần khiến claim phủ định `"does NOT focus"` vẫn ra `supported=True`; `CitationValidator` không từ chối `source_id="unknown"` / `retrieval_method=""`. |
| **DEF-07** | **MEDIUM** | `src/rag/lifecycle.py#L32-L65`, `L299-L310` | `ALLOWED_TRANSITIONS` cho phép `LLM_GENERATED` đi qua `QUARANTINED -> ARCHIVED -> restore_source() -> DRAFT -> PENDING_REVIEW`. |
| **DEF-08** | **LOW** | `src/rag/service.py#L71-L145` | `KnowledgeRAGService` chưa gắn vào `CorePipelineService`/`app.py`; khi `claims=None` chỉ trả `supporting_evidence[0]`. |
| **DEF-09** | **LOW** | `src/rag/lifecycle.py#L312-L360` | `update_source()` chưa chặn duplicate chunk hashes giữa các version và đọc/ghi trên các kết nối tách rời. |

---

## 7. Acceptance Criteria Evaluation & Final Recommendation

- **Tiêu chí Gate #1 (Không có CRITICAL hoặc HIGH defect):** **FAIL** (`DEF-01` HIGH, `DEF-02` HIGH).
- **Quyết định cuối cùng:** **`NOT_APPROVED`**.

### Kế hoạch khắc phục đề xuất (Remediation Plan trước khi tái nghiệm thu)
1. **Khắc phục `DEF-01` (Bắt buộc):** Tách biệt trạng thái xuất bản của phiên bản đang chạy (`published_version` / bảng `knowledge_versions`) khỏi trạng thái biên tập nháp (`active_version` / `DRAFT`) để `list_published_chunks()`, `filter_authorized_hits()` và `detect_drift()` tiếp tục phục vụ `v1.0.0` trong khi `v1.1.0` đang ở trạng thái `DRAFT`.
2. **Khắc phục `DEF-02` (Bắt buộc):** Mở rộng `_SECRET_TEXT_PATTERNS` trong `src/core/utils/state_manager.py` (hoặc bộ lọc riêng cho audit log) để che `Authorization: Basic ...`, `password=`, `api_key=`, `secret=`, `token=`, và khóa `sk-...`.
3. **Khắc phục các lỗi `MEDIUM` ưu tiên (`DEF-03`..`DEF-07`):** Bật `PRAGMA foreign_keys = ON` trong `_connect()`, gộp ghi outbox `PENDING` vào cùng transaction với `_transition()`, bổ sung `"cpa"`, `"cac"`, `"true profit"` và xử lý temporal/scope trong `AbstentionEvaluator`, kiểm tra phủ định và metadata rỗng/`unknown` trong `CitationValidator`, và chặn `restore_source()` cho `LLM_GENERATED` từ `QUARANTINED`/`ARCHIVED`.
4. **Bổ sung regression tests** cho toàn bộ các kịch bản đối kháng nêu trên trước khi thực hiện lại Closure Audit.
