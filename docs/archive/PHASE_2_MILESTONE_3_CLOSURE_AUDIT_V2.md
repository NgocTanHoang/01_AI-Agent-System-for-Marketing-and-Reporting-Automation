# INDEPENDENT CLOSURE AUDIT — PHASE 2, MILESTONE 3 (AUDIT V2)

**Dự án:** AI Marketing Intelligence Platform *(General Marketing Intelligence Platform)*  
**Phiên bản kiểm toán:** Independent Closure Audit v2 (Post-Remediation `DEF-01` – `DEF-09`)  
**Chính sách thực hiện:** **STRICT READ-ONLY** — không chỉnh sửa bất kỳ source code, test, config, database, `.env`, hoặc tài liệu hiện có nào. Toàn bộ kiểm tra thực thi trên `.\venv\Scripts\python.exe` (Python `3.11.9`, `pytest 9.0.3`) với thư mục tạm biệt lập (`tmp_path` / `TemporaryDirectory`).  
**Quyết định nghiệm thu cuối cùng:** **`M3_NOT_ACCEPTED`**

---

## 1. Executive Summary

Kiểm toán độc lập lần thứ hai đối với Phase 2 — Milestone 3 cho thấy đợt remediation vừa qua đã giải quyết thực chất nhiều vấn đề cốt lõi, nổi bật là:
- **`DEF-01` (HIGH — PASS):** Đã tách biệt trạng thái làm việc (`active_version`/`DRAFT`) khỏi phiên bản phục vụ (`published_version` + `knowledge_versions.lifecycle_status='PUBLISHED'`). Tạo draft `v1.1.0` không còn làm mất quyền truy xuất của `v1.0.0`, không báo drift giả, và deprecate khi đang có draft vẫn thu hồi sạch cả 2 version.
- **`DEF-07` (Quarantine Bypass — PARTIAL):** Các đường vòng `QUARANTINED -> ARCHIVED -> restore_source()` và `QUARANTINED -> REJECTED -> ARCHIVED -> restore_source()` đều giữ nguyên trạng thái `QUARANTINED`, provenance gốc bất biến, và `create_human_verified_derivative()` tạo nguồn mới ở `PENDING_REVIEW` có lineage rõ ràng.
- **`DEF-08` (PASS) & `DEF-09` (PASS):** Chọn evidence riêng cho từng claim (kể cả `answer_text` và `claims=None`), concurrent `update_source`, concurrent `publish_source`, và concurrent `sync_source` chạy an toàn không mất dữ liệu.
- **Toàn bộ `138` pytest tests, `compileall`, ESLint, Vite build và Data Integrity đều PASS.**

Tuy nhiên, các phép thử đối kháng độc lập vẫn phát hiện **2 defect mức HIGH (`AUD2-01`, `AUD2-02`)**, **3 defect mức MEDIUM (`AUD2-03`, `AUD2-04`, `AUD2-05`)**, và **1 defect mức LOW (`AUD2-06`)**:
1. **`AUD2-01` [HIGH — DEF-02 FAIL]:** `redact_sensitive_text()` dùng `_KEY_VALUE_SECRET_RE` không khớp được chuỗi JSON có dấu ngoặc kép bao quanh tên khóa (ví dụ `{"password": "MySecretPassword123", "api_key": "fake-key-abc12345", "secret": "TopSecret999"}`), khiến secret bị ghi **nguyên văn** vào SQLite `knowledge_audit_logs.reason` và `knowledge_versions.reason`.
2. **`AUD2-02` [HIGH — DEF-04 FAIL]:** Hàm migration `_ensure_foreign_keys_on_existing_tables()` trong `src/rag/lifecycle_store.py` chạy `INSERT INTO index_sync_records_fk_new SELECT * FROM index_sync_records` theo thứ tự cột vị trí sau khi `ALTER TABLE ADD COLUMN idempotency_key` nối cột mới vào cuối bảng cũ (`updated_at` đứng trước `idempotency_key` ở bảng cũ, nhưng đứng sau ở bảng mới). Khi mở bất kỳ SQLite DB pre-remediation nào có dữ liệu trong `index_sync_records`, migration bị crash ngay lập tức với `sqlite3.IntegrityError: NOT NULL constraint failed: index_sync_records_fk_new.updated_at` (hoặc tráo cột `updated_at` và `idempotency_key`).

### Phân tách 4 mức độ xác minh (Evidence Maturity)
| Mức độ xác minh | Trạng thái thực tế | Giải thích |
|---|---|---|
| **Implementation exists** | **YES** | Toàn bộ module M3.1–M3.5 và `redaction.py` tồn tại trong `src/rag/` và `src/core/utils/`. |
| **Implementation integrated** | **PARTIAL (Service Layer Only)** | Các module M3 kết nối trong `KnowledgeRAGService`; chưa nối vào `CorePipelineService`/`app.py` (đúng chủ trương giữ `rag_v2_enabled=False`). |
| **Behavior verified (`tmp_path`)** | **PARTIAL / FAIL on `AUD2-01`, `AUD2-02`** | `138/138` test pass trên DB/index tạm, nhưng kiểm thử đối kháng phát hiện `AUD2-01` (HIGH) và `AUD2-02` (HIGH). |
| **Production behavior verified** | **NOT VERIFIED** | `rag_v2_enabled = False` và `data/knowledge_lifecycle.db` chưa tồn tại (`False`) trong môi trường production. |

---

## 2. Audit Scope & Constraints

- **Strict Read-Only:** Không sửa/tạo/xóa file code, test, config, DB, `.env`, `CHANGELOG.md`, hay tài liệu cũ; chỉ tạo duy nhất `docs/PHASE_2_MILESTONE_3_CLOSURE_AUDIT_V2.md`.
- **Environment:** `.\venv\Scripts\python.exe` (Python `3.11.9`, `pytest 9.0.3`; `.venv` không tồn tại). Không cài thêm package, không gọi Live LLM API, không dùng Docker.
- **Isolation:** Mọi probe đối kháng và test chạy trên `tempfile.TemporaryDirectory(ignore_cleanup_errors=True)` / `tmp_path`.

---

## 3. Files & Functions Inspected

- **Tài liệu đã đọc:** `docs/PHASE_2_MILESTONE_3_CLOSURE_AUDIT.md`, `docs/PHASE_2_MILESTONE_3_REMEDIATION_PLAN.md`, `docs/PHASE_2_MILESTONE_3_REMEDIATION_REPORT.md`, `docs/PHASE_2_MILESTONE_3_TEST_REPORT.md`, `docs/PHASE_2_MILESTONE_3_IMPLEMENTATION_PLAN.md`, `docs/TECHNICAL_DESIGN.md`, `docs/MARKETING_KNOWLEDGE_SPECIFICATION.md`, `CHANGELOG.md`.
- **Mã nguồn đã kiểm tra trực tiếp:**
  - `src/rag/lifecycle_store.py` (`CanonicalKnowledgeStore`, `_configure_connection`, `transaction`, `_init_schema`, `_ensure_foreign_keys_on_existing_tables`, `list_published_chunks`, `build_chunk_lookup`)
  - `src/rag/lifecycle.py` (`KnowledgeLifecycleService`, `ALLOWED_TRANSITIONS`, `_enforce_quarantine_invariant`, `create_source`, `_transition`, `publish_source`, `restore_source`, `update_source`, `restore_version`, `create_human_verified_derivative`, `_validate_chunks_within_version`)
  - `src/rag/index_sync.py` (`KnowledgeIndexSynchronizer`, `DriftReport`, `sync_source`, `detect_drift`, `reconcile`, `rebuild_all`, `filter_authorized_hits`)
  - `src/rag/citations.py` (`CitationBuilder`, `CitationValidator`, `_validate_structure`, `_validate_evidence_integrity`, `_check_deterministic_contradictions`, `evaluate_claim_grounding`)
  - `src/rag/abstention.py` (`AbstentionEvaluator`, `_UNSUPPORTED_METRIC_PATTERNS`, `_ROAS_UNSUPPORTED_RE`, `_extract_conflict_context`, `_detect_conflicts`, `evaluate`)
  - `src/rag/service.py` (`KnowledgeRAGService`, `_decompose_claims`, `_select_candidate_citations`, `query_grounded`)
  - `src/rag/schemas.py`, `src/rag/bm25.py`, `src/rag/dense_retriever.py`, `src/rag/hybrid_retriever.py`, `src/rag/processing.py`
  - `src/core/utils/redaction.py`, `src/core/utils/state_manager.py`
  - `src/core/knowledge/taxonomy.py`, `src/core/knowledge/schemas.py`, `src/core/knowledge/registry.py`
- **Test suites đã đọc & chạy:** `tests/unit/test_rag_citations.py`, `tests/unit/test_rag_abstention.py`, `tests/unit/test_rag_lifecycle.py`, `tests/unit/test_rag_index_sync.py`, `tests/integration/test_rag_milestone3_e2e.py`, và toàn bộ `tests/` (`138` tests).

---

## 4. DEF-01 – DEF-09 Verification Matrix

| DEF | Severity | Trạng thái Audit V2 | File & Line Range | Bằng chứng Test & Probe |
|---|---|---|---|---|
| **DEF-01** | HIGH | **PASS** | `src/rag/lifecycle_store.py#L370-L460`, `src/rag/lifecycle.py#L286-L406,L505-L603`, `src/rag/index_sync.py#L200-L254,L364-L401` | `test_def01_*` PASS + probe `deprecate_source` khi có draft mở: `v1_status=DEPRECATED`, `v2_status=DEPRECATED`, `pub_ver=None`, `pub_chunks=0`, `drift=False`. |
| **DEF-02** | HIGH | **FAIL** (`AUD2-01`) | `src/core/utils/redaction.py#L16-L20,L48-L59`, `src/rag/lifecycle_store.py#L406-L450` | Bearer, Basic, URL, multiline, plain KV PASS; nhưng JSON-quoted keys (`"password": "..."`, `"api_key": "..."`, `"secret": "..."`) bị lọt và lưu nguyên văn vào SQLite `knowledge_audit_logs.reason` và `knowledge_versions.reason`. |
| **DEF-03** | MEDIUM | **PARTIAL** (`AUD2-03`) | `src/rag/lifecycle_store.py#L126-L148`, `src/rag/lifecycle.py#L266-L406`, `src/rag/index_sync.py#L102-L198,L256-L362` | Rollback tx (before/during outbox) + retry idempotent + `reconcile()` PASS; nhưng `rebuild_all()` để lại bản ghi outbox `PENDING` chưa chuyển `SYNCED`. Lưu ý: thao tác không cần sync index (`create`/`update`/`submit`/`verify`/`restore`) commit lifecycle+audit trong cùng tx không tạo outbox thừa. |
| **DEF-04** | MEDIUM | **FAIL** (`AUD2-02`) | `src/rag/lifecycle_store.py#L108-L148,L230,L242-L306` | DB mới bật `PRAGMA foreign_keys = 1` và chặn orphan/cascade PASS; nhưng mở DB legacy trước remediation có dữ liệu `index_sync_records` bị crash `IntegrityError: NOT NULL constraint failed: index_sync_records_fk_new.updated_at`. |
| **DEF-05** | MEDIUM | **PARTIAL** (`AUD2-06`) | `src/rag/abstention.py#L45-L272` | CPA, CAC, true profit, AOV, verified ROAS và disambiguation theo period/market/channel/metric PASS; câu hỏi ngắn `"What is ROAS?"` với kết quả rỗng trả `INSUFFICIENT_EVIDENCE` thay vì cảnh báo proxy/attribution, và `measurement_methodology` chưa có trong context. |
| **DEF-06** | MEDIUM | **PARTIAL** (`AUD2-04`) | `src/rag/citations.py#L156-L457` | 4 lớp tách bạch; chặn phủ định (`not`/`does NOT`), numeric/entity/period-conflict và `source_id="unknown"`/`retrieval_method=""` PASS; nhưng claim tự bịa mốc thời gian `Q1 2026` khi evidence không ghi kỳ vẫn trả `supported=True`. |
| **DEF-07** | MEDIUM | **PARTIAL** (`AUD2-05`) | `src/rag/lifecycle.py#L41-L78,L137-L142,L487-L503,L604-L744` | Mọi đường chuyển trạng thái gián tiếp giữ `LLM_GENERATED` ở `QUARANTINED`, provenance gốc bất biến, derivative ở `PENDING_REVIEW`; nhưng `create_human_verified_derivative()` bỏ qua `_validate_chunks_within_version()` nên cho phép tạo derivative trùng `chunk_id`. |
| **DEF-08** | LOW | **PASS** | `src/rag/service.py#L85-L215` | Multi-claim, multi-evidence cho 1 claim (`2` citations), `claims=None`, và `answer_text` decomposition PASS; vẫn tách biệt khỏi `CorePipelineService`/`app.py` với `rag_v2_enabled=False`. |
| **DEF-09** | LOW | **PASS** | `src/rag/lifecycle.py#L241-L258,L505-L629` | Duplicate chunk/content, `metadata_revision=True`, `restore_version()`, `idempotency_key`, concurrent `update_source`, concurrent `publish_source`, và concurrent `sync_source` PASS (ngoại trừ lỗ hổng trong derivative `AUD2-05`). |

---

## 5. Test Results & Exit Codes (Independent Run)

| Hạng mục | Lệnh thực thi | Kết quả quan sát | Exit Code |
|---|---|---|---|
| Python `compileall` | `.\venv\Scripts\python.exe -m compileall -q src app.py main.py` | Sạch lỗi | `0` |
| Targeted M3 Suite (`5` files) | `.\venv\Scripts\python.exe -m pytest tests/unit/test_rag_citations.py tests/unit/test_rag_abstention.py tests/unit/test_rag_lifecycle.py tests/unit/test_rag_index_sync.py tests/integration/test_rag_milestone3_e2e.py -v` | `20 passed, 15 warnings in 9.80s` | `0` |
| Full Pytest Suite | `.\venv\Scripts\python.exe -m pytest -q` | `138 passed, 42 warnings in 60.68s` | `0` |
| Frontend ESLint & Vite Build | `cd frontend; npm run lint; npm run build` | `ESLINT_EXIT=0`, `✓ built in 2.47s` (`1795 modules transformed`), `BUILD_EXIT=0` | `0` |
| Coverage | `importlib.util.find_spec('pytest_cov')` / `'coverage'` | `NOT EXECUTED` (`False` / `False`) | N/A |

---

## 6. Integration Chain & Failure Recovery Results

- **Chuỗi tích hợp đầy đủ (`Lifecycle -> SQLite Transaction -> Audit Log + Outbox -> Dense + BM25 -> Authorized Retrieval -> Citation Validation -> Abstention`):** Chạy PASS trong môi trường `tmp_path` (`test_m3_end_to_end_lifecycle_sync_grounded_citations_and_abstention`, `test_def08_per_claim_evidence_selection_and_full_chain_failure_recovery`). Identity, `source_version`, provenance và authorization context nhất quán xuyên suốt chuỗi.
- **Failure Injection & Recovery:**
  - Rollback trước/trong khi ghi outbox: lifecycle, audit log và outbox đều rollback sạch (`0` bản ghi mồ côi).
  - Lỗi Dense (`FailingDense`) và lỗi BM25 (`OSError`): outbox lưu trạng thái `DRIFTED` với chi tiết lỗi; `reconcile()` phục hồi về `SYNCED`.
  - **Giới hạn phát hiện (`AUD2-03`):** Khi đồng bộ ban đầu chạy ở chế độ `synchronizer=None` (hoặc crash ngay sau commit SQLite để lại outbox `PENDING`), hàm `rebuild_all()` tái tạo xong Dense & BM25 nhưng **không** cập nhật các bản ghi outbox `PENDING` sang `SYNCED` (trong khi `reconcile()` có cập nhật).

---

## 7. SQLite Schema & Migration Findings (`AUD2-02`)

- **Kiểm tra FK & Schema mới:** `PRAGMA foreign_keys` trả về `1` trên `_connect()` và `transaction()`; không có `ON DELETE CASCADE`; bảng mới có đủ `FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id)`.
- **Phát hiện lỗi Migration Legacy (`AUD2-02` HIGH):** Khi khởi tạo `CanonicalKnowledgeStore` trên một SQLite DB kiểu pre-remediation có sẵn dữ liệu trong `index_sync_records`:
  1. `_init_schema()` gọi `_ensure_column(conn, "index_sync_records", "idempotency_key", "TEXT")` nên cột `idempotency_key` nằm ở **vị trí cuối cùng** (sau `updated_at`).
  2. `_ensure_foreign_keys_on_existing_tables()` (`src/rag/lifecycle_store.py#L260-L300`) định nghĩa bảng mới `index_sync_records_fk_new` với `idempotency_key` đứng **trước** `updated_at`, rồi chạy `INSERT INTO index_sync_records_fk_new SELECT * FROM index_sync_records`.
  3. Hệ quả thực tế đo được: `ERROR: IntegrityError: NOT NULL constraint failed: index_sync_records_fk_new.updated_at` (vì `idempotency_key` là `NULL` bị map vào cột `updated_at NOT NULL`). Nếu `idempotency_key` khác `NULL`, hai cột sẽ bị tráo dữ liệu âm thầm.
- **Trạng thái production:** `data/knowledge_lifecycle.db` hiện **không tồn tại** (`False`).

---

## 8. Security & Redaction Findings (`AUD2-01`)

- **Đạt:** Bearer, `Authorization: Basic ...`, standalone `Basic <base64>==`, URL query `?api_key=...&token=...`, multiline `PASSWORD:` / `AUTHORIZATION: BASIC ...`, và các provider prefix (`nvapi-`, `gsk_`, `sk-or-`, `sk-proj-`) đều bị che sạch.
- **Lỗ hổng thực tế (`AUD2-01` HIGH):** `_KEY_VALUE_SECRET_RE` trong `src/core/utils/redaction.py#L16-L20` dùng `\b(password|...|secret|...)( \s*[:=]\s* )...`, không cho phép dấu `"` hoặc `'` kết thúc tên khóa trước dấu `:`/`=`. Do đó, mọi payload JSON như `{"password": "MySecretPassword123", "api_key": "fake-key-abc12345", "secret": "TopSecret999"}` khi truyền qua `reason` hoặc `actor` bị lưu **nguyên văn** vào SQLite `knowledge_audit_logs.reason` và `knowledge_versions.reason` (`leaked_in_sqlite: true`).

---

## 9. Synthetic Marketing Data Architecture Assessment (Section 13 — Architectural Recommendation)

> Đánh giá theo mục 13: đây là **kiến nghị kiến trúc cho milestone tiếp theo**, không phải defect làm FAIL tiêu chí M3 ban đầu.

- **Khả năng phân biệt hiện tại:**
  - `src/core/knowledge/taxonomy.py#L92` có `KnowledgeOriginCategory.INTERNAL_SYNTHETIC_DATASET`, tách biệt với `UNVERIFIED_OR_LLM_GENERATED` (`#L94`) và `ESTABLISHED_DOMAIN_KNOWLEDGE` (`#L90`).
  - `src/core/knowledge/schemas.py#L57-L61` chặn `INTERNAL_SYNTHETIC_DATASET` gắn nhãn `VERIFIED_AUTHORITATIVE`.
- **Khoảng trống kiến trúc cần bổ sung:**
  1. **Gộp nhầm `EvidenceOrigin` trong Citation (`src/rag/citations.py#L43`):** `INTERNAL_SYNTHETIC_DATASET` hiện bị gán chung vào `evidence_origin = "internal_data"`, làm người dùng cuối không phân biệt được dữ liệu vận hành nội bộ thật (`INTERNAL_PROJECT_DATA`) với dữ liệu mô phỏng (`INTERNAL_SYNTHETIC_DATASET`).
  2. **Thiếu metadata nguồn gốc mô phỏng:** Chưa có trường `data_authenticity` (`real_world_external | real_world_internal | synthetic_simulated | llm_generated_unverified | unverified_content`), `simulation_method`, `generated_at`, `simulation_scope`, `dataset_lineage`, và cờ `real_world_usage_allowed: bool`.
  3. **Chưa chặn nâng cấp sai ngữ cảnh:** `create_human_verified_derivative()` hiện chưa ngăn việc tái gắn nhãn một nguồn synthetic thành `COMPANY_REPORT_CASE_STUDY` / `INDUSTRY_EMPIRICAL` dùng như bằng chứng thị trường ngoài đời.
- **Đề xuất thiết kế Provenance cho Synthetic Marketing Knowledge:**
  - Mở rộng `EvidenceOrigin` thêm `"synthetic_simulation"` và gắn badge hiển thị rõ `[SYNTHETIC / SIMULATED]` trên citation.
  - Thêm block `SyntheticProvenance` tùy chọn trên `SourceMetadataInput` / `KnowledgeSourceRecord` (lưu `simulation_method`, `generated_at`, `simulation_scope`, `dataset_lineage`, `real_world_usage_allowed=False`).
  - Thêm rule trong `AbstentionEvaluator` / `CitationValidator`: cho phép dùng synthetic data cho demo, kiểm thử công thức, case study mô phỏng, nhưng tự động cảnh báo hoặc abstain nếu truy vấn yêu cầu xác thực doanh nghiệp/chiến dịch ngoài đời thực.

---

## 10. Data Integrity Before vs After

| Thành phần | Baseline (Trước Remediation) | Audit V2 (Hiện tại) | Trạng thái |
|---|---|---|---|
| `data/raw/marketing_intelligence.db` | `5,627,904 bytes`, `mtime=1796248699` | `5,627,904 bytes`, `mtime=1796248699` | **UNCHANGED** |
| `data/memory.db` | `258,048 bytes`, `mtime=1796250836` | `258,048 bytes`, `mtime=1796250836` | **UNCHANGED** |
| `data/knowledge_lifecycle.db` | `False` (không tồn tại) | `False` (không tồn tại) | **UNCHANGED** |
| `.env` (SHA-256) | `e879f7a092f083f948ea1ba4274bccfe63e50d66f132bc05bed96b60f47249c6` | `e879f7a092f083f948ea1ba4274bccfe63e50d66f132bc05bed96b60f47249c6` | **UNCHANGED** |
| `rag_v2_enabled` | `False` | `False` | **UNCHANGED** |
| ChromaDB `brand_knowledge` | `43` chunks | `43` chunks | **UNCHANGED** |
| ChromaDB `good_reports` | `None` | `None` | **UNCHANGED** |

---

## 11. New Defects Register (`AUD2-01` – `AUD2-06`)

### `AUD2-01` — HIGH (Related: `DEF-02`)
- **Root cause:** `_KEY_VALUE_SECRET_RE` trong `src/core/utils/redaction.py#L16-L20` yêu cầu dấu `:`/`=` đứng ngay sau từ khóa không có dấu ngoặc kép đóng của JSON key (`"password": "..."`).
- **Evidence:** Probe ghi `json.dumps({"password": "MySecretPassword123", "api_key": "fake-key-abc12345", "secret": "TopSecret999"})` vào `create_source(..., reason=...)` lưu nguyên văn vào SQLite `knowledge_audit_logs.reason` và `knowledge_versions.reason` (`leaked_in_sqlite: true`).
- **Reproduction:** Gọi `redact_sensitive_text('{"password": "MySecretPassword123", "api_key": "fake-key-abc12345"}')` -> trả về nguyên văn không che.
- **Impact:** Mọi JSON payload/exception/reason chứa credential ghi qua lifecycle hoặc sync đều bị lộ secret trong SQLite persistent storage.
- **Recommended remediation:** Hỗ trợ optional quotes quanh key name trong `_KEY_VALUE_SECRET_RE` (ví dụ `["']?(password|...)["']?\s*[:=]\s*...`) và parse/sanitize JSON string khi hợp lệ.
- **Acceptance criteria:** `redact_sensitive_text()` che 100% giá trị trong JSON single-line, multiline, escaped JSON và đọc lại từ SQLite không còn nguyên văn.

### `AUD2-02` — HIGH (Related: `DEF-04`)
- **Root cause:** `_ensure_foreign_keys_on_existing_tables()` (`src/rag/lifecycle_store.py#L260-L300`) dùng `INSERT INTO index_sync_records_fk_new SELECT * FROM index_sync_records` theo vị trí cột, không khớp thứ tự cột sau khi `ALTER TABLE ADD COLUMN idempotency_key` nối cột mới vào cuối bảng cũ.
- **Evidence:** Khởi tạo `CanonicalKnowledgeStore(legacy_db)` trên DB schema pre-remediation có 1 dòng trong `index_sync_records` -> crash `IntegrityError: NOT NULL constraint failed: index_sync_records_fk_new.updated_at`.
- **Reproduction:** Tạo SQLite DB theo schema M3 ban đầu (trước remediation), chèn 1 dòng vào `knowledge_sources` và `index_sync_records`, sau đó gọi `CanonicalKnowledgeStore(legacy_db)`.
- **Impact:** Bất kỳ database lifecycle nào tồn tại từ trước remediation sẽ lỗi toàn phần khi khởi động hoặc tráo cột `updated_at` / `idempotency_key`.
- **Recommended remediation:** Luôn chỉ định danh sách cột tường minh `INSERT INTO {table}_fk_new (col1, col2, ...) SELECT col1, col2, ... FROM {table}` (và thêm test migration từ schema pre-remediation có dữ liệu mẫu).
- **Acceptance criteria:** Migration từ DB pre-remediation có dữ liệu ở cả 4 bảng thành công không lỗi, giữ nguyên 100% giá trị cột và bật `FOREIGN KEY` đầy đủ.

### `AUD2-03` — MEDIUM (Related: `DEF-03`)
- **Root cause:** `KnowledgeIndexSynchronizer.rebuild_all()` (`src/rag/index_sync.py#L313-L362`) không cập nhật các bản ghi `index_sync_records` đang ở trạng thái `PENDING`/`DRIFTED`/`FAILED` sang `SYNCED` sau khi rebuild thành công (khác với `reconcile()` tại `#L289-L300`).
- **Evidence:** Probe `probe_def03_rebuild_pending_left`: publish với `synchronizer=None` tạo outbox `PENDING`, sau đó gọi `sync2.rebuild_all()` -> `list_sync_records()` vẫn còn `["PENDING"]`.
- **Reproduction:** Publish source khi `synchronizer=None`, rồi chạy `rebuild_all()`.
- **Impact:** Outbox giữ trạng thái `PENDING` cũ dù index đã đồng bộ sạch sau recovery bằng `rebuild_all()`.
- **Recommended remediation:** Áp dụng vòng cập nhật outbox `overall != SYNCED -> SYNCED` trong `rebuild_all()` tương tự `reconcile()`.
- **Acceptance criteria:** Sau `rebuild_all()` thành công (`overall == SYNCED`), không còn outbox record `PENDING`/`DRIFTED`/`FAILED`.

### `AUD2-04` — MEDIUM (Related: `DEF-06`)
- **Root cause:** `_check_deterministic_contradictions()` (`src/rag/citations.py#L262-L265`) chỉ báo `TIME_PERIOD_MISMATCH` khi `c_periods and e_periods and c_periods.isdisjoint(e_periods)`. Khi evidence **không** nêu mốc thời gian (`e_periods` rỗng) nhưng claim tự gắn mốc `"In Q1 2026..."`, kiểm tra bị bỏ qua.
- **Evidence:** Probe `cl_period_fab`: evidence `"TikTok Galaxy S26 campaign focuses on AI camera."`, claim `"In Q1 2026 TikTok Galaxy S26 campaign focuses on AI camera."` -> trả về `(True, "supported", None)`.
- **Reproduction:** Chạy `CitationValidator.validate()` với claim chứa năm/quý và evidence không chứa mốc thời gian.
- **Impact:** Cho phép claim tự bịa mốc thời gian (`Q1 2026`) vẫn được đánh dấu `supported=True`.
- **Recommended remediation:** Nếu `c_periods` khác rỗng mà `e_periods` rỗng (hoặc metadata chunk không có `period`), đánh dấu `TIME_PERIOD_UNVERIFIED` / `supported=False` (`unverified`).
- **Acceptance criteria:** Claim có mốc thời gian cụ thể không được đánh dấu `supported=True` nếu evidence và metadata đều không chứa mốc thời gian đó.

### `AUD2-05` — MEDIUM (Related: `DEF-07`, `DEF-09`)
- **Root cause:** `create_human_verified_derivative()` (`src/rag/lifecycle.py#L631-L744`) gọi `self.store.serialize_chunks(chunks)` nhưng không gọi `self._validate_chunks_within_version(serialized)` trước khi insert vào `knowledge_versions`.
- **Evidence:** Probe `probe_def07_multistep`: gọi `create_human_verified_derivative(..., chunks=[{"chunk_id":"d1","text":"same"},{"chunk_id":"d1","text":"same2"}])` -> `ALLOWED_DUP_CHUNK_ID` (thành công dù trùng `chunk_id`).
- **Reproduction:** Truyền 2 chunk cùng `chunk_id` vào `create_human_verified_derivative()`.
- **Impact:** Phá vỡ invariant uniqueness của `chunk_id` trong cùng một version trên đường tạo derivative.
- **Recommended remediation:** Gọi `self._validate_chunks_within_version(serialized, allow_duplicate_chunks=allow_duplicate_chunks)` trong `create_human_verified_derivative()`.
- **Acceptance criteria:** Trùng `chunk_id` trong `create_human_verified_derivative()` bị từ chối với `ValueError`.

### `AUD2-06` — LOW (Related: `DEF-05`)
- **Root cause:** `_ROAS_UNSUPPORTED_RE` (`src/rag/abstention.py#L65-L68`) chỉ khớp cụm `"verified/actual/multi-touch roas"`, và `_extract_conflict_context()` (`#L123-L165`) chưa trích xuất `measurement_methodology`.
- **Evidence:** Probe `probe_def05_plain_roas_empty`: `AbstentionEvaluator().evaluate(query="What is ROAS?", ...)` trên kết quả rỗng trả về `INSUFFICIENT_EVIDENCE` (chỉ nhắc chung `"No verified knowledge chunks matched"` mà chưa tự động gắn cảnh báo `metric.roas_proxy`: `budget` ≠ `actual spend`, single-touch attribution).
- **Recommended remediation:** Khi truy vấn hỏi `ROAS` và không có bằng chứng phù hợp, bổ sung `missing_information` từ `metric.roas_proxy` về yêu cầu `attributed_revenue` + `actual_spend`, và bổ sung nhận diện `measurement_methodology` trong `_extract_conflict_context()`.
- **Acceptance criteria:** Truy vấn `ROAS` thiếu dữ liệu/attribution phản ánh đúng giới hạn từ `metrics.yaml`, và hai nguồn khác phương pháp đo không bị gộp xung đột sai.

---

## 12. Remaining Technical Debt & Unverified Areas

- **Technical Debt:**
  - Deterministic grounding (`src/rag/citations.py`) chưa phân tích quan hệ chủ-vị ngữ (ví dụ `"AI camera focuses on TikTok Galaxy S26 campaign."` vẫn đạt `supported=True`).
  - `publish_source()` (`src/rag/lifecycle.py#L443-L454`) đọc `src.active_version` bên ngoài `transaction()` trước khi truyền vào `_transition()`.
  - `KnowledgeRAGService` chưa tích hợp vào `CorePipelineService`/`app.py` (chờ Phase 3 + Phase 5 Auth/RBAC).
  - Synthetic Data Provenance separation (Mục 9 / Section 13).
- **Limitations & Unverified Areas:**
  - `data/knowledge_lifecycle.db` chưa tồn tại trong production nên hành vi dữ liệu thật và migration thực địa chưa được xác minh.
  - `rag_v2_enabled=False` nên luồng phục vụ RAG v2 trên runtime production chưa được kích hoạt/kiểm chứng.
  - Code coverage: `NOT EXECUTED` (`pytest_cov`/`coverage` chưa cài đặt).
  - Live LLM API và Docker không nằm trong phạm vi thực thi.

---

## 13. Final Acceptance Decision: **`M3_NOT_ACCEPTED`**

Theo quy tắc nghiệm thu nghiêm ngặt (không hạ severity và không chấp nhận khi còn defect `HIGH`), Milestone 3 **chưa đạt điều kiện nghiệm thu (`M3_NOT_ACCEPTED`)** do còn 2 defect mức **HIGH**:
1. **`AUD2-01` (HIGH):** Sửa `redact_sensitive_text()` để che triệt để credential trong chuỗi JSON có ngoặc kép quanh key (`"password": "..."`, `"api_key": "..."`, `"secret": "..."`).
2. **`AUD2-02` (HIGH):** Sửa `_ensure_foreign_keys_on_existing_tables()` dùng danh sách cột tường minh khi copy dữ liệu migration và bổ sung test migration trên SQLite DB pre-remediation có dữ liệu sẵn.

Ngoài ra, khuyến nghị xử lý đồng thời 3 defect **MEDIUM** (`AUD2-03` cập nhật outbox trong `rebuild_all()`, `AUD2-04` chặn claim bịa mốc thời gian khi evidence không có period, `AUD2-05` validate duplicate `chunk_id` trong `create_human_verified_derivative()`) trước khi gửi kiểm toán lại (Audit V3).
