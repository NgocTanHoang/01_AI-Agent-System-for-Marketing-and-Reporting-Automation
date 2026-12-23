# PHASE 2 — MILESTONE 3 REMEDIATION V2 REPORT

**Dự án:** AI Marketing Intelligence Platform (*General Marketing Intelligence Platform*)  
**Tham chiếu kiểm toán:** `docs/PHASE_2_MILESTONE_3_CLOSURE_AUDIT_V2.md` (`M3_NOT_ACCEPTED`)  
**Trạng thái cuối cùng:** **`REMEDIATION_COMPLETE`** *(Đủ điều kiện cho đợt Closure Audit V3 độc lập — không tự thực hiện Audit V3)*.

---

## 1. Tóm tắt điều hành (Executive Summary)

Đợt Remediation V2 đã khắc phục triệt để toàn bộ **6 findings (`AUD2-01` – `AUD2-06`)** từ Audit V2 (gồm 2 HIGH, 3 MEDIUM, 1 LOW), bảo toàn nguyên vẹn toàn bộ 138 bài test trước đó, giữ `rag_v2_enabled = False`, và không thay đổi bất kỳ dữ liệu legacy/production nào:
- **Python `compileall`:** `COMPILEALL_EXIT=0`
- **Targeted M3 Suite (`5` files):** `27 passed, 19 warnings in 13.20s` (`EXIT 0`)
- **Full Pytest Suite:** `145 passed, 46 warnings in 71.25s` (`EXIT 0`)
- **Frontend ESLint & Vite Build:** `ESLINT_EXIT=0`, `BUILD_EXIT=0` (`✓ built in 4.18s`, `1795 modules transformed`)
- **Coverage:** `NOT EXECUTED` (`pytest_cov: False`, `coverage: False` — không cài package mới)

---

## 2. Chi tiết khắc phục từng Finding (`AUD2-01` – `AUD2-06`)

| Finding | Mức độ | Root Cause | Files / Functions đã sửa | Giải pháp đã áp dụng | Test hồi quy & Tích hợp |
|---|---|---|---|---|---|
| **`AUD2-01`** | **HIGH** | `_KEY_VALUE_SECRET_RE` không khớp JSON quoted keys (`"password": "..."`, `"api_key": "..."`, `"secret": "..."`), làm secret lọt vào SQLite `knowledge_audit_logs.reason` và `knowledge_versions.reason`. | `src/core/utils/redaction.py` (`redact_sensitive_text`, `_QUOTED_KEY_SECRET_RE`, `_KEY_VALUE_SECRET_RE`, `sanitize_structured_payload`) | Ưu tiên parse JSON (`json.loads`) và Python dict/list (`ast.literal_eval`) để redaction đệ quy bằng `sanitize_structured_payload()`. Bổ sung `_QUOTED_KEY_SECRET_RE` cho malformed/escaped JSON và giới hạn unquoted URL query value trước `&` để giữ lại query param bình thường. | `test_aud2_01_json_nested_malformed_url_and_sqlite_persistence_redaction` (xác minh trực tiếp các dòng raw SQLite) |
| **`AUD2-02`** | **HIGH** | `_ensure_foreign_keys_on_existing_tables()` dùng `INSERT INTO index_sync_records_fk_new SELECT *` theo vị trí cột, gây `IntegrityError` / tráo cột sau `ALTER TABLE ADD COLUMN idempotency_key`. | `src/rag/lifecycle_store.py` (`_ensure_foreign_keys_on_existing_tables`, `get_foreign_key_constraints`) | Đọc `PRAGMA table_info`, kiểm tra 0 orphan rows, chạy trong `SAVEPOINT`, xóa temp table bị kẹt nếu có, copy bằng **danh sách cột tường minh** (`INSERT INTO ... (cols) SELECT cols`), đối chiếu row count trước khi `DROP TABLE`, và chạy `PRAGMA foreign_key_check` sau migration. Không dùng `ON DELETE CASCADE`. | `test_aud2_02_sqlite_fk_migration_fixtures_and_idempotency` (7 fixtures: pre-remediation, altered `idempotency_key`, populated sync/audit, partial migration, idempotent re-open, orphan rejection) |
| **`AUD2-03`** | **MEDIUM** | `rebuild_all()` không cập nhật các bản ghi outbox `PENDING`/`DRIFTED`/`FAILED` sau khi tái tạo index. | `src/rag/index_sync.py` (`KnowledgeIndexSynchronizer.rebuild_all`) | Sau khi rebuild Dense và BM25, cập nhật toàn bộ outbox record chưa `SYNCED` theo đúng `overall_status` (`SYNCED` khi cả 2 thành công; `DRIFTED`/`FAILED` kèm status từng backend và lỗi đã redact khi thất bại một phần/toàn phần). | `test_aud2_03_rebuild_all_outbox_state_semantics_and_failures` |
| **`AUD2-04`** | **MEDIUM** | `_check_deterministic_contradictions()` bỏ qua trường hợp claim có mốc thời gian (`Q1 2026`, `last quarter`) nhưng evidence không có thông tin thời gian. | `src/rag/citations.py` (`ClaimRecord.temporal_grounding_status`, `_RELATIVE_TIME_RE`, `_evaluate_temporal_grounding`, `evaluate_claim_grounding_detailed`, `CitationValidator.validate`) | Tách trạng thái `temporal_grounding_status` (`not_applicable`, `supported`, `missing_temporal_evidence`, `temporal_contradiction`). Claim có mốc thời gian nhưng evidence thiếu thời gian (kể cả khi chỉ có `created_at`) bị đánh `supported=False`, `grounding_status="unverified"`, `TEMPORAL_EVIDENCE_MISSING`. | `test_aud2_04_temporal_claim_grounding_cases`, `test_aud2_end_to_end_temporal_grounding_derivative_and_roas_integration` |
| **`AUD2-05`** | **MEDIUM** | `create_human_verified_derivative()` bỏ qua `_validate_chunks_within_version()` và thiếu `idempotency_key`. | `src/rag/lifecycle.py` (`create_human_verified_derivative`, `publish_source`, `_transition`) | Gọi `_validate_chunks_within_version(serialized, allow_duplicate_chunks=...)`, hỗ trợ `idempotency_key` trong `BEGIN IMMEDIATE` transaction, giữ nguyên provenance gốc bất biến và lineage, đồng thời chuyển check `is_deleted` của `publish_source()` vào trong transaction. | `test_aud2_05_derivative_duplicate_validation_idempotency_and_concurrency` |
| **`AUD2-06`** | **LOW** | Truy vấn `"What is ROAS?"` rỗng thiếu cảnh báo `metric.roas_proxy`; `_extract_conflict_context()` chưa tách `measurement_methodology`. | `src/rag/abstention.py` (`_ROAS_DEFINITION_RE`, `_ROAS_COMPUTE_RE`, `_ROAS_PLAIN_RE`, `_METHODOLOGY_TERMS`, `_extract_conflict_context`, `_detect_conflicts`, `evaluate`) | Phân biệt câu hỏi định nghĩa khái niệm ROAS (`SUFFICIENT_EVIDENCE` khi có knowledge), câu hỏi tính ROAS thiếu `actual spend` + `attributed revenue` (`UNSUPPORTED_BY_DATA`), và `"What is ROAS?"` thiếu evidence (`INSUFFICIENT_EVIDENCE` kèm `ROAS_PROXY_LIMITATIONS_APPLICABLE`). Bổ sung `measurement_methodology` vào disambiguation xung đột. | `test_aud2_06_roas_conceptual_vs_actual_and_methodology_conflicts`, `test_aud2_end_to_end_temporal_grounding_derivative_and_roas_integration` |

---

## 3. Data Integrity Before vs After & Migration Evidence

| Thành phần | Trước Remediation V2 | Sau Remediation V2 | Trạng thái |
|---|---|---|---|
| `data/raw/marketing_intelligence.db` | `5,627,904 bytes`, `mtime=1796248699` | `5,627,904 bytes`, `mtime=1796248699` | **UNCHANGED** |
| `data/memory.db` | `258,048 bytes`, `mtime=1796250836` | `258,048 bytes`, `mtime=1796250836` | **UNCHANGED** |
| `data/knowledge_lifecycle.db` | `False` (không tồn tại) | `False` (không tồn tại) | **UNCHANGED** |
| `.env` (SHA-256) | `e879f7a092f083f948ea1ba4274bccfe63e50d66f132bc05bed96b60f47249c6` | `e879f7a092f083f948ea1ba4274bccfe63e50d66f132bc05bed96b60f47249c6` | **UNCHANGED** |
| `rag_v2_enabled` | `False` | `False` | **UNCHANGED** |
| ChromaDB `brand_knowledge` | `43` chunks | `43` chunks | **UNCHANGED** |
| ChromaDB `good_reports` | `None` | `None` | **UNCHANGED** |

- **Bằng chứng tương thích Migration:** Đã kiểm chứng trên 7 temporary SQLite databases mô phỏng đủ các trạng thái schema pre-remediation, schema đã `ALTER TABLE ADD COLUMN idempotency_key`, partial migration có temp table sót lại, re-open idempotent và DB có orphan records. Toàn bộ giá trị cột (`updated_at`, `idempotency_key`, `error_message`, audit logs) được bảo toàn chính xác và `PRAGMA foreign_key_check` trả về rỗng.

---

## 4. Remaining Technical Debt & Unverified Areas

- **Technical Debt còn lại:**
  - Deterministic grounding (`src/rag/citations.py`) chưa phân tích quan hệ ngữ nghĩa chủ-vị ngữ đầy đủ (ví dụ đảo vai trò chủ ngữ/tân ngữ vẫn cần NLI/LLM ở các phase sau nếu muốn kiểm chứng sâu).
  - Synthetic Data Provenance separation (theo Mục 13 của Audit V2 — kiến nghị cho milestone tiếp theo, không làm thay đổi scope M3).
  - `KnowledgeRAGService` vẫn giữ tách biệt khỏi `CorePipelineService`/`app.py` với `rag_v2_enabled = False` cho đến Phase 3/5.
- **Giới hạn chưa xác minh:** `data/knowledge_lifecycle.db` chưa tồn tại trong production; `rag_v2_enabled = False` nên runtime production chưa chạy RAG v2; Coverage `NOT EXECUTED`.
