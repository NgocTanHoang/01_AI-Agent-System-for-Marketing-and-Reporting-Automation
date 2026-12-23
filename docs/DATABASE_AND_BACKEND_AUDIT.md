# BÁO CÁO KIỂM TOÁN DATABASE SCHEMA, TOÀN VẸN DỮ LIỆU & BACKEND (READ-ONLY)

> **Trạng thái thực thi:** Kiểm toán chỉ đọc (`mode=ro`) trên dữ liệu thực tế. Không có lệnh `INSERT`, `UPDATE`, `DELETE`, `ALTER TABLE` hay thay đổi `.env` nào được chạy lên dữ liệu gốc.
> **Môi trường kiểm toán:** `data/raw/marketing_intelligence.db`, `data/memory.db`, `data/knowledge_lifecycle.db`, `data/chromadb/` (`bm25_index_v2.json`), mã nguồn `src/` và `app.py`.

---

## 1. Tổng quan Kiểm tra Toàn vẹn & Cấu trúc 3 SQLite DB

| Database | Dung lượng (bytes) | Số bảng | `journal_mode` | `PRAGMA integrity_check` | `PRAGMA foreign_key_check` | `PRAGMA user_version` | Trạng thái tổng quát |
|---|---:|---:|---|---|---|---|---|
| `data/raw/marketing_intelligence.db` | 6.991.872 | 5 | `wal` | `ok` | `[]` (0 vi phạm) | `0` | Thiếu `NOT NULL`, `CHECK`, `UNIQUE(month_period, model_name)`; không có migration runner |
| `data/memory.db` | 290.816 | 2 | **`delete`** | `ok` | `[]` (0 vi phạm) | `0` | Chưa bật `WAL`, thiếu FK `learning_signals.run_id -> run_history(run_id)`, thiếu index |
| `data/knowledge_lifecycle.db` | 126.976 | 4 | `wal` | `ok` | `[]` (0 vi phạm) | `0` | FK và `NOT NULL` tốt; thiếu index trên `knowledge_audit_logs`, `knowledge_sources`, `index_sync_records` |

---

## 2. Bảng Tổng hợp Phát hiện theo Mức độ (`P0` – `P3`)

| ID | Vấn đề phát hiện | Mức độ | Bằng chứng thực tế | Hướng xử lý |
|---|---|---|---|---|
| **P1-1** | **Rò rỉ SQLite connection & thiếu `PRAGMA foreign_keys = ON` / `busy_timeout`** | **P1 High** | `src/core/repository.py` thiếu `PRAGMA foreign_keys = ON` và 6 hàm (`_ensure_indexes`, `fetch_rows`, `fetch_one`, `execute_safe_query`, `list_indexes`, `schema_reference`) dùng `with self._connect(...) as conn:` không qua `contextlib.closing(...)` (chỉ commit/rollback, không đóng handle). `src/memory.py` có 9 chỗ `with sqlite3.connect(path) as conn:` không đóng handle, không `busy_timeout`, không `foreign_keys`, không `WAL` (gây khóa file trên Windows khi chạy `Get-FileHash`). `src/tools.py` mở `sqlite3.connect(db_path)` không `mode=ro`, không `closing`, kèm chuỗi lỗi mã hóa UTF-8 (`"Ä iá»‡n tá»­"`). `src/rag/lifecycle_store.py` chưa set `PRAGMA busy_timeout = 30000`. | **Đã sửa ở tầng code** (không đụng DB gốc) |
| **P1-2** | **Thiếu kiểm tra Path Traversal & HTTP 422 trên endpoint Artifact/Report/Upload** | **P1 High** | `DatabaseTool.load_dashboard_artifact(run_id)` và `load_agent_logs(run_id)` nối thẳng `run_id` vào `self.runs_dir / f"{run_id}_*.json"` mà không chặn `..`/`/`/`\`. `GET /api/report/{report_id}` và `/api/report/{report_id}/pdf` trong `app.py` quét toàn bộ 132 file `.md` trước khi từ chối `report_id` độc hại. `POST /api/knowledge/upload` không bắt `ValueError` khi enum metadata (`domain`, `knowledge_type`, ...) không hợp lệ dẫn tới lỗi 500 thay vì 422. | **Đã sửa ở tầng code** |
| **P1-3** | **Dynamic SQL chưa có giới hạn thời gian thực thi (`set_progress_handler`)** | **P1 High** | `DatabaseTool.execute_safe_query()` đã chặn từ khóa phá hoại, `mode=ro`, `query_only = ON` và ép `LIMIT 50`, nhưng chưa có `set_progress_handler` để ngắt truy vấn `WITH RECURSIVE` tiêu tốn CPU/RAM. | **Đã sửa ở tầng code** |
| **P1-4** | **Lỗi hiển thị Multi-Provider trong `src/api/settings_routes.py`** | **P1 High** | Đọc nhầm key `llm_cfg.get("fallback_models")` thay vì `llm_cfg.get("fallbacks")`, gán cứng `"api_key_configured": True`, và bỏ qua `GROQ_API_KEY`, `CEREBRAS_API_KEY`, `LLM_PROVIDER_CHAIN` trong `.env` (dù `.env` có đủ key hợp lệ cho cả 4 provider: NVIDIA NIM, OpenRouter, Groq, Cerebras). | **Đã sửa ở tầng code** |
| **P1-5** | **Thiếu ràng buộc `NOT NULL`/`CHECK`/`FK`/`INDEX` trong schema 3 DB** | **P1 High** | 5 bảng trong `marketing_intelligence.db` có **0** ràng buộc `NOT NULL` và **0** `CHECK`; `sales_performance` thiếu `UNIQUE(month_period, model_name)`. `memory.db` dùng `journal_mode=delete`, `learning_signals.run_id` thiếu FK và index. `knowledge_audit_logs` có **0 index**; `knowledge_sources` và `index_sync_records` thiếu index lọc trạng thái. | **Chờ duyệt migration SQL** (Mục 5) |
| **P1-6** | **Lỗi nhãn & bố cục PDF (`src/core/pdf_report.py`)** | **P1 High** | `Biểu đồ 2` vẽ `datasets[0]` (`ROI (Proxy)` giá trị 10–33) nhưng đặt tiêu đề `"Hiệu quả Chuyển đổi"` và thiếu đơn vị trục X (`x`); `Biểu đồ 4` cắt cụt tên chiến dịch ở 26 ký tự và làm chú thích rơi mồ côi sang đầu Trang 4; `Biểu đồ 3` thiếu ghi chú `partial month` (`2024-07`, `2026-07`); mục `6. Kế hoạch Hành động Ưu tiên` chỉ fallback 1 dòng mỏng. | **Đã sửa ở tầng code** |
| **P2-1** | **1 nhóm dòng trùng lặp hoàn toàn trong `sales`** | **P2 Medium** | Kiểm tra `GROUP BY` toàn bộ cột phi-ID trên 37.297 dòng `sales` phát hiện `duplicate_groups = 1` (4 bảng còn lại bằng 0). | **Chờ duyệt migration / dedup** |
| **P2-2** | **Dữ liệu tháng biên không đủ ngày (`partial month`)** | **P2 Medium** | `2024-07` chỉ có **12 ngày** (`2024-07-20..31`, 608 dòng, 29,21 tỷ VND) và `2026-07` chỉ có **6 ngày** (`2026-07-01..06`, 317 dòng, 18,43 tỷ VND), trong khi các tháng đủ ngày đạt ~75–118 tỷ VND. | **Đã bổ sung ghi chú trên PDF Biểu đồ 3** |
| **P2-3** | **Phễu chuyển đổi (`conversion_funnel`) dùng ước lượng `transactions * 50`** | **P2 Medium** | `src/core/utils/dashboard_builder.py` dòng 126 dùng `metrics["transactions"] * 50` (= 1.864.850) cho bước `Độ phủ` thay vì `total_reach` thực tế từ `marketing_campaigns` (193.348.172). Giữ nguyên để tránh phá hợp đồng test UI cũ, ghi nhận để chuẩn hóa ở bản sau. | **Ghi nhận backlog** |
| **P2-4** | **Tồn đọng 3 nguồn dữ liệu test trong `knowledge_lifecycle.db`** | **P2 Medium** | `mock_brand_playbook` (6 chunks), `mock_campaign_guideline` (7 chunks), `golden_test_promo_2026_4fc38676` (1 chunk) chiếm **14/47 chunks (29,8%)** ở trạng thái `PUBLISHED`. Hiện được lọc lúc runtime ở Live Mode (`runtime_adapter.py`). Đồng bộ giữa Lifecycle DB, BM25 và Chroma v2 khớp **100%** (10 nguồn = 10 `SYNCED` = 47 docs BM25 = 47 vectors). | **Ghi nhận vận hành** (có thể Archive qua UI/API khi cần) |
| **P2-5** | **Độ lệch giữa `memory.db` (`run_history`) và tệp trên đĩa `data/processed/`** | **P2 Medium** | `run_history` có 102 bản ghi: 97 bản ghi có file `.md` tương ứng, 5 bản ghi test/lỗi không có file (`apitest01`, `mockrun1`, `okrun001`, `fail001`, `dash001`). Trên đĩa có 132 file `.md` (trong đó 35 file `Obsidian_Intelligence_Report_*` cũ không nằm trong `memory.db`) và 170 file trong `data/processed/agent_traces/`. | **Ghi nhận dọn dẹp artifact cũ** |
| **P2-6** | **Ghi `pipeline_state.json` chưa atomic, `LLM_TIMEOUT = 600s`, chưa có Auth/RBAC & chỉ chạy 1 pipeline đồng thời** | **P2 Medium** | `PipelineStateManager.save_state()` ghi trực tiếp `write_text(...)`; `POST /api/run-pipeline` trả `409 Conflict` nếu đang có run `RUNNING`; chưa có lớp xác thực Auth/RBAC trên `/api/*`. | **Ghi nhận Production Hardening** (không tự ý thêm Auth/Queue theo phạm vi) |
| **P3-1** | **Cấu hình tĩnh cũ trong `config/pipeline.json` và `src/config.py`** | **P3 Low** | `config/pipeline.json` vẫn giữ `allowed_regions: ["North", "South", "Central", "Highlands"]` dạng tiếng Anh; `src/config.py` vẫn giữ `reference_roi_data` mẫu cũ. | **Ghi nhận dọn dẹp** |
| **P3-2** | **Tồn tại collection Chroma cũ `brand_knowledge` (43 vectors)** | **P3 Low** | Song song với `marketing_knowledge_v2` (47 vectors), `brand_knowledge` cũ vẫn nằm trong `data/chromadb/`. | **Ghi nhận dọn dẹp** |

---

## 3. Đối soát Chất lượng Dữ liệu & Công thức KPI (Phần B)

### 3.1 Kiểm tra chất lượng 5 bảng nghiệp vụ (`marketing_intelligence.db`)
- **`sales` (37.297 dòng):** Không có cột `revenue` riêng; doanh thu được tính bằng `units_sold * unit_price`. Tổng sản lượng = **141.097 máy**, tổng doanh thu = **2.048.209.000.000 VND** (**2,05 nghìn tỷ VND**), **ASP = 14.516.319 VND**. `bad_units = 0`, `bad_price = 0`, `orphan_campaign_ids = 0`, `nulls = 0` trên mọi cột trừ `campaign_id` (3.229 dòng NULL).
- **Tách bạch Organic vs Paid:**
  - **Organic (`campaign_id IS NULL`):** 3.229 dòng (8,66% số dòng) — doanh thu **712.498.200.000 VND (34,79%)**.
  - **Paid (`campaign_id IS NOT NULL`):** 34.068 dòng (91,34% số dòng) — doanh thu **1.335.710.800.000 VND (65,21%)**.
- **`marketing_campaigns` (50 dòng):** Tổng ngân sách = **99.812.846.038 VND**, tổng conversions = **92.604**, tổng reach = **193.348.172**. `bad_budget = 0`, `bad_roi = 0`, `bad_conv = 0`, `bad_reach = 0`, `inverted_dates = 0`, `campaigns_without_sales = 0`.
- **Đối soát `sales` vs `sales_performance` (399 dòng):** Khớp **100%** trên toàn bộ 399 cặp `(month_period, model_name)` — **0 dòng sai lệch** sản lượng và doanh thu.
- **`social_sentiment` (1.000 dòng) & `competitor_products` (8 dòng):** 0 NULL, 0 trùng lặp.

### 3.2 Kiểm toán công thức `src/core/metrics.py` & giải thích số liệu thực tế
1. **ROAS & ROI (Proxy):**
   - `roas_proxy = attributed_revenue / total_spend` = `1.335.710.800.000 / 99.812.846.038 = 13,38x`. Tử số đã **loại bỏ hoàn toàn doanh thu Organic** (`campaign_id IS NULL`); mẫu số tính trên tổng ngân sách toàn bộ 50 chiến dịch (cả 50 đều có giao dịch).
   - `roi_proxy = (attributed_revenue - total_spend) / total_spend = 12,38x` (chưa trừ COGS).
2. **Tỷ lệ chuyển đổi / Reach:** `92.604 / 193.348.172 = 0,0479%` (hiển thị **0,05%**). Đã có bảo vệ chia cho 0 (`if total_reach > 0 else None`).
3. **Vì sao `Instagram` đạt `ROI TB (Proxy) = 32,97x` trong khi chiến dịch mạnh nhất (`Always-On Apple Momentum Burst (ID: 22)`, YouTube) chỉ là `23,38x`?**
   - Kênh **`Instagram`** chỉ có **duy nhất 1 chiến dịch** (`Creator Push Apple Prime Conversion (ID: 8)`): `budget = 899.639.100 VND`, `sales_rev = 30.560.000.000 VND`, `conversions = 955`, `reach = 1.730.636`, `roi = (30,56 tỷ - 0,90 tỷ) / 0,90 tỷ = 32,97x`. Vì chỉ có 1 chiến dịch, cả trung bình không trọng số lẫn có trọng số của Instagram đều là **32,97x**.
   - `metrics.py` chọn `best_campaign` không chỉ theo `roi` mà theo **điểm hiệu quả tổng hợp** `campaign_success_score = (roi / max_roi) * 50 + (conversions / max_conv) * 30 + (reach / max_reach) * 20`: chiến dịch `ID: 22` (YouTube) có `2.567` conversions và `4.680.160` reach (doanh thu `61,61 tỷ`), đạt điểm tổng hợp cao hơn `ID: 8` (`955` conversions, `1.730.636` reach), nên `ID: 22` là `best_campaign` dù ROI `23,38x` thấp hơn `32,97x`.
   - Đối với kênh có nhiều chiến dịch, `channel_revenue[ch]["avg_roi"]` là **trung bình cộng không trọng số** cột `marketing_campaigns.roi`: ví dụ `Google Search` có `avg_roi = 14,19x` (weighted = `14,18x`), `YouTube` có `avg_roi = 12,57x` (weighted = `12,62x`).
4. **Nguyên nhân gốc lỗi Radar 14 trục trước đây:** Xác nhận hoàn toàn do fixture test cũ `frontend/tests/fixtures/dashboard_snapshot.json` (đã sửa ở lượt trước); `dashboard_builder.py` ở backend đã gom đúng 8 kênh duy nhất từ `metrics["channel_revenue"]`.

---

## 4. Đồng bộ RAG & Bảo mật Backend (Phần C)

- **Đồng bộ Lifecycle DB – BM25 – Chroma v2:** 10 nguồn `PUBLISHED` (`is_deleted = 0`), tổng số chunks = **47**, `index_sync_records` = **10 `SYNCED` (0 lỗi)**, `bm25_index_v2.json` = **47 docs**, Chroma `marketing_knowledge_v2` = **47 embeddings** (khớp 100%).
- **An toàn HTML trong PDF (`src/core/pdf_report.py`):** Mọi giá trị động đưa vào `fitz.Story` đều đi qua `_esc()` (`html.escape(..., quote=True)` + `_strip_markdown_artifacts()`).
- **Bảo mật & Giới hạn vận hành chưa thay đổi (chờ quyết định kiến trúc):** Chưa có Auth/RBAC trên `/api/*` và pipeline giới hạn 1 job `RUNNING` tại một thời điểm (`409 Conflict`).

---

## 5. Đề xuất SQL Migration Script (PROPOSED ONLY — CHƯA THỰC THI)

> **Cảnh báo an toàn:** KHÔNG chạy trực tiếp các script dưới đây lên DB gốc nếu chưa sao lưu (`data/backups/`) và kiểm thử trên bản sao.

### 5.1 `data/memory.db` (`user_version: 0 -> 1`)
```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE INDEX IF NOT EXISTS idx_signals_run_id ON learning_signals(run_id);
CREATE INDEX IF NOT EXISTS idx_run_history_pinned_id ON run_history(pinned DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_run_history_timestamp ON run_history(timestamp DESC);

PRAGMA user_version = 1;
```

### 5.2 `data/knowledge_lifecycle.db` (`user_version: 0 -> 1`)
```sql
CREATE INDEX IF NOT EXISTS idx_ks_status_deleted
    ON knowledge_sources(lifecycle_status, is_deleted, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_ks_domain_type
    ON knowledge_sources(domain, knowledge_type);
CREATE INDEX IF NOT EXISTS idx_audit_source_time
    ON knowledge_audit_logs(source_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_sync_source_status
    ON index_sync_records(source_id, overall_status);

PRAGMA user_version = 1;
```

### 5.3 `data/raw/marketing_intelligence.db` (`user_version: 0 -> 1`)
```sql
-- 1. Loại bỏ 1 nhóm dòng trùng lặp trong sales (chỉ thực hiện sau khi đối chiếu bản sao)
-- DELETE FROM sales WHERE id NOT IN (
--     SELECT MIN(id) FROM sales
--     GROUP BY brand, model_name, spec_variant, units_sold, unit_price,
--              region, customer_age_group, payment_method, launch_date, campaign_id, price_bin
-- );

-- 2. Thêm unique index chống trùng (month_period, model_name) trên sales_performance
CREATE UNIQUE INDEX IF NOT EXISTS uq_sales_perf_month_model
    ON sales_performance(month_period, model_name);

-- 3. Nâng cấp CHECK/NOT NULL trên các bảng cần tái tạo bảng (staging -> copy -> rename)
-- trong phiên bảo trì chính thức, sau đó:
PRAGMA user_version = 1;
```
