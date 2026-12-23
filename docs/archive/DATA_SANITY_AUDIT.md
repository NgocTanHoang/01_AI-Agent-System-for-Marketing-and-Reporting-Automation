# Data Realism & Metric Formula Sanity Audit

**Ngày kiểm toán:** 2026-12-03  
**Phạm vi:** Chỉ đọc (`read-only`) trên `data/raw/marketing_intelligence.db`, `src/init_db.py`, `src/core/metrics.py`, `src/core/utils/dashboard_builder.py`, và bộ kiểm thử `tests/`. Không chỉnh sửa DB hay mã nguồn.

---

## 1. Thống kê dữ liệu thô từ SQLite (`data/raw/marketing_intelligence.db`)

### 1.1. Bảng `sales` (35.876 dòng, `2024-07-20` → `2026-07-06`)

| Chỉ số | MIN | MAX | AVG | SUM |
|---|---:|---:|---:|---:|
| `units_sold` (máy/dòng) | 1 | 2.939 | 72,25 | **2.592.024** |
| `unit_price` (VND) | 7.200.000 | 41.000.000 | 23.524.768,65 | — |
| `units_sold * unit_price` (VND) | 7.200.000 | 94.048.000.000 | 1.659.815.835,10 | **59.547.552.900.000** |

- **ASP toàn danh mục:** `59.547.552.900.000 / 2.592.024 = 22.973.380,22 VND/máy`.
- **Liên kết `campaign_id`:** `distinct_campaign_ids = 50`, `null_campaign_rows = 0` (100% dòng bán hàng đều gắn `campaign_id` từ `1` đến `50`).
- **Phân bố theo năm (`launch_date`):**
  - `2024`: 20.198 dòng | `1.452.603` máy | `33.263.774.000.000 VND` (~33,26 nghìn tỷ)
  - `2025`: 14.306 dòng | `1.049.411` máy | `24.196.726.100.000 VND` (~24,20 nghìn tỷ)
  - `2026`: 1.372 dòng | `90.010` máy | `2.087.052.800.000 VND` (~2,09 nghìn tỷ)

### 1.2. Bảng `marketing_campaigns` (50 chiến dịch, `2024-07-20` → `2026-07-10`)

| Chỉ số | MIN | MAX | AVG | SUM |
|---|---:|---:|---:|---:|
| `budget` (VND) | 364.826.649 | 3.881.540.399 | 2.744.505.816,52 | **137.225.290.826** |
| `reach` (impressions) | 3.425.302 | 37.045.464 | 26.010.046,32 | **1.300.502.316** |
| `conversions` | 5.853 | 98.809 | 51.840,48 | **2.592.024** |
| `roi` (cột lưu sẵn trong DB) | 784,56 | 1.317,92 | 924,46 | — |

### 1.3. Kiểm tra đơn vị tính & nguyên nhân sinh dữ liệu `59,55 nghìn tỷ VND`
- **Không có lỗi lệch đơn vị tính giữa 2 bảng:** cả `sales.unit_price` (`7,2M – 41M VND`) và `marketing_campaigns.budget` (`364,8M – 3,88B VND`) đều đang tính theo **VND**, không có bảng nào bị tính theo nghìn VND hay nhân trùng hệ số ở tầng query.
- **Nguyên nhân gốc nằm ở tham số mô phỏng trong `src/init_db.py` (`_simulate_720_days_data`, dòng 142–344):**
  1. Hệ thống mô phỏng **50 chiến dịch chạy đồng thời mỗi ngày suốt 721 ngày** (`50 × 721 = 36.050` lượt chạy chiến dịch/ngày, trừ vài ngày anomaly có 0 conversion → còn **35.876 dòng** trong `sales`).
  2. Mỗi ngày, mỗi chiến dịch dùng `base_spend` từ `1,5M–5M VND` (kênh chính) hoặc `150k–500k VND` (Affiliate/Retail/Instagram), nhân hệ số mùa vụ/lương/lễ (`spend_mult * trend_mult`), rồi chia cho `cpc = random.randint(1500, 3500)` VND (`src/init_db.py:271-274`).
  3. Sau đó lấy `clicks * cvr` với `cvr = random.uniform(0.015, 0.04) * conv_mult` (và `× 1.5` cho iPhone, `src/init_db.py:276-280`), rồi gán trực tiếp `units_sold = conversions` (`src/init_db.py:280`).
  4. Với `CPC ≈ 2.500 VND` và `CVR ≈ 4,7%`, **chi phí trung bình để bán được 1 chiếc smartphone 23 triệu VND chỉ là `137.225.290.826 / 2.592.024 = 52.941 VND/máy`** (tức ~0,23% giá bán máy). Điều này tạo ra **2,59 triệu máy bán ra trong 2 năm (~3.595 máy/ngày)** và doanh thu tích lũy **59,55 nghìn tỷ VND** trên tổng ngân sách chỉ **137,2 tỷ VND**.
  5. Ngoài ra, cột `marketing_campaigns.roi` trong `src/init_db.py:319` đang tính bằng công thức giả lập cứng:
     `round(((agg["conversions"] * 500000) / agg["spend"]) * 100, 2)` (giả định biên lợi nhuận cố định `500.000 VND/đơn` bất kể bán Redmi Note 14 hay Galaxy Z Fold 7, và nhân 100 thành %, ra mức `784,56 – 1.317,92`).

---

## 2. Xác minh công thức ROAS / ROI Proxy trong `src/core/metrics.py`

Trong `MetricsTool.compute()` (`src/core/metrics.py:100-112`):

```python
total_revenue = float(sum(_safe_int(row.get("units_sold")) * _safe_float(row.get("unit_price")) for row in sales))
total_spend = float(sum(_safe_float(row.get("budget")) for row in campaigns))
profit_proxy = total_revenue - total_spend
roas_proxy = (total_revenue / total_spend) if total_spend > 0 else None
roi_proxy = (profit_proxy / total_spend) if total_spend > 0 else None
```

- **Kiểm chứng số học trên DB hiện tại:**
  - `ROAS (Proxy) = 59.547.552.900.000 / 137.225.290.826 = 433,9404x` → hiển thị **`433.94x`**.
  - `ROI (Proxy) = (59.547.552.900.000 - 137.225.290.826) / 137.225.290.826 = 432,9404x` → hiển thị **`432.94x`**.
  - `Lợi nhuận (Proxy) = 59.547.552.900.000 - 137.225.290.826 = 59.410.327.609.174 VND` (`59,41 nghìn tỷ VND`).
- **Xác minh liên kết Attribution & Nhãn mô tả:**
  - Bảng `sales` **CÓ** khóa ngoại `campaign_id` trỏ tới `marketing_campaigns(id)` (35.876/35.876 dòng đều khớp `campaign_id`, 0 dòng NULL/organic).
  - Tuy nhiên, hàm `compute()` đang chia **tổng `SUM(sales.revenue)` toàn danh mục** cho **tổng `SUM(marketing_campaigns.budget)`** mà **không lọc `campaign_id IS NOT NULL`** (tức là công thức *Blended Portfolio Revenue-to-Budget Ratio*, chỉ trùng với tổng `attributed_revenue` vì dữ liệu giả lập hiện không có doanh thu organic).
  - Do đó, nhãn *"Doanh thu phân bổ đơn chạm chia cho ngân sách chiến dịch (proxy)"* tại `src/core/utils/dashboard_builder.py:51` **chưa chính xác về mặt kỹ thuật** so với công thức thực tế trong `metrics.py` (vì `metrics.py` không thực hiện lọc/phân bổ đơn chạm mà đang lấy toàn bộ doanh thu chia tổng ngân sách, đồng thời toàn bộ 100% doanh số trong DB đang bị gán hết cho paid ads mà không có baseline organic).

---

## 3. Xác minh tính nhất quán giữa `sales` và `sales_performance`

| Bảng | Số dòng | Khoảng thời gian | Tổng `units_sold` | Tổng doanh thu (VND) |
|---|---:|---|---:|---:|
| `sales` | 35.876 | `2024-07-20` → `2026-07-06` (`launch_date`) | **2.592.024** | **59.547.552.900.000** |
| `sales_performance` | 375 | `2024-07` → `2026-07` (`month_period`) | **2.592.024** | **59.547.552.900.000** |

- **Kết luận:** Tổng `units_sold` và tổng doanh thu giữa `sales` và `sales_performance` **khớp tuyệt đối 100%** (chênh lệch `0`).
- **Lưu ý phụ phát hiện trong `src/init_db.py:301`:** Khi ghi từng dòng `sales`, trường `launch_date` bị random lùi về quá khứ `(start_date + timedelta(days=random.randint(0, max(1, days_since_start))))`, khiến phân bố doanh thu theo năm trên bảng `sales` lệch hẳn về năm 2024 (`33,26 nghìn tỷ` năm 2024 so với `24,20 nghìn tỷ` năm 2025), trong khi `sales_performance.month_period` lại ghi theo ngày mô phỏng thực tế `current_date`. Nếu truy vấn theo thời gian trên `sales.launch_date` và `sales_performance.month_period` sẽ cho đường xu hướng theo tháng/năm khác nhau.

---

## 4. Kiểm tra đồng bộ ngôn ngữ UI (`CTR` và `CPC`)

Trong `src/core/utils/dashboard_builder.py:60-75`:
```python
KPIValue(
    key="ctr",
    label="CTR",
    value=None,
    display_value="N/A (Unsupported)",
    status="missing",
    description=missing.get("CTR", ""),
),
KPIValue(
    key="cpc",
    label="CPC",
    value=None,
    display_value="N/A (Unsupported)",
    status="missing",
    description=missing.get("CPC", ""),
),
```
Giá trị `missing.get("CTR")` và `missing.get("CPC")` được lấy từ `MetricsTool._build_registry_metadata()` (`src/core/metrics.py:88-91`) và hiện trả về nguyên văn tiếng Anh:
- **CTR:** `"UNSUPPORTED because clicks and impressions columns are absent from schema."`
- **CPC:** `"UNSUPPORTED because clicks and actual spend telemetry are absent from schema."`

Trong khi đó, 6 thẻ KPI còn lại (`Doanh thu`, `Số lượng bán`, `Lợi nhuận (Proxy)`, `Tỷ lệ chuyển đổi / Reach`, `ROAS (Proxy)`, `ROI (Proxy)`) đều dùng mô tả tiếng Việt.

---

## 5. Đề xuất 2 phương án xử lý & tác động tới 207 bài test

### Phương án A — Giữ nguyên DB, sửa công thức & chuẩn hóa nhãn / ngôn ngữ UI
- **Nội dung thực hiện:**
  1. Trong `src/core/metrics.py`: tách rõ `attributed_revenue` (chỉ tính các dòng `sales` có `campaign_id` hợp lệ khớp `marketing_campaigns.id`) với `total_revenue`; tính `roas_proxy = attributed_revenue / total_spend` (hoặc giữ tên *Blended Revenue / Budget Ratio* nếu tính trên `total_revenue`).
  2. Trong `src/core/utils/dashboard_builder.py`: sửa mô tả `ROAS (Proxy)` cho trung thực với công thức thực chạy (*"Tỷ lệ doanh thu toàn danh mục trên tổng ngân sách chiến dịch (Blended Ratio, proxy)"* hoặc *"Doanh thu gắn mã chiến dịch / Tổng ngân sách (proxy)"*), và bổ sung ánh xạ mô tả tiếng Việt cho `CTR` và `CPC` (giữ nguyên `unavailable_metrics` trong `metrics.py` để không vỡ contract backend).
- **Ưu điểm:** Không thay đổi `marketing_intelligence.db`, không ảnh hưởng dữ liệu lịch sử đã chạy.
- **Nhược điểm:** Con số doanh thu (`59,55 nghìn tỷ VND`) và ROAS (`433.94x`) vẫn giữ nguyên mức phi thực tế từ dữ liệu giả lập cũ.
- **Tác động tới 207 bài test:** **Gần như bằng 0.** Kiểm tra toàn bộ `tests/` cho thấy không có bài test nào assert chuỗi mô tả tiếng Việt của `dashboard_builder.py` cho `CTR`/`CPC`/`ROAS`.

### Phương án B — Hiệu chỉnh lại scale dữ liệu giả lập (`src/init_db.py`) sát thực tế bán lẻ smartphone & re-seed DB
- **Mục tiêu scale thực tế (chuỗi bán lẻ smartphone quy mô vừa–lớn tại Việt Nam trong 2 năm / 720 ngày):**
  - **Doanh thu 2 năm:** khoảng **3.000 – 6.000 tỷ VND** (tương đương ~125–250 tỷ VND/tháng, ~130.000–260.000 máy trong 2 năm với ASP ~22–23 triệu VND).
  - **Ngân sách marketing 2 năm:** khoảng **250 – 450 tỷ VND** (~7%–8% doanh thu tổng, gồm cả paid + organic).
  - **ROAS (Proxy):** khoảng **8x – 20x** (cụ thể: nếu ~75% doanh thu gắn chiến dịch và CPA smartphone thực tế đạt **1,1 – 2,5 triệu VND/máy**, thì ROAS đạt ~10x–18x, phản ánh đúng ngành bán lẻ điện máy/smartphone).
  - **Sửa thêm 2 điểm kỹ thuật trong `src/init_db.py`:**
    - Lưu `sales.launch_date` theo đúng `current_date` thay vì random lùi về `start_date` (`dòng 301`), đảm bảo `sales` và `sales_performance` khớp cả theo từng tháng/năm.
    - Bổ sung một tỷ lệ đơn hàng organic (`campaign_id = NULL`, ví dụ 20%–30% số dòng) để `attributed_revenue` khác `total_revenue` một cách tự nhiên, giúp phép đo ROAS thực sự có ý nghĩa attribution.
    - Việt hóa mô tả `CTR`/`CPC` và làm rõ nhãn `ROAS (Proxy)` trong `dashboard_builder.py`.
- **Tác động tới 207 bài test hiện tại:**
  - Qua rà soát `tests/`, **không có bài test nào hardcode các con số `59,547...`, `2,592,024`, `433.94` hay `22,973,380`**.
  - Có **10 tệp test** gọi `init_db(str(db_path))` để tạo DB tạm thời trong `tmp_path` (chủ yếu kiểm tra schema, row count > 0, trạng thái `PARTIALLY_SUPPORTED` / `UNSUPPORTED`, hoặc pipeline E2E):
    1. `tests/integration/test_milestone0_integration_closure.py`
    2. `tests/integration/test_pipeline_rag_v2_dual_flag_e2e.py`
    3. `tests/integration/test_rag_milestone3_e2e.py`
    4. `tests/integration/test_uat_14_scenarios.py`
    5. `tests/security/test_security_audit_m9.py`
    6. `tests/unit/test_live_stabilization_patch.py`
    7. `tests/unit/test_observability_and_reliability.py`
    8. `tests/unit/test_release_readiness_m10.py`
    9. `tests/unit/test_tool_registry.py`
    10. `tests/unit/test_web_app_apis.py`
  - **Lưu ý khi áp dụng Phương án B:** Nếu `init_db.py` giữ nguyên `CAMPAIGN_COUNT = 50`, các bảng tồn tại đầy đủ và mỗi bảng vẫn có dữ liệu non-empty, hầu hết 207 bài test sẽ tiếp tục PASS; tuy nhiên cần chạy lại toàn bộ `pytest -q` sau khi hiệu chỉnh vì các bài test UAT/integration có thể kiểm tra điều kiện có sẵn dữ liệu cho từng chiến dịch/tháng/khu vực cụ thể. Ngoài ra, nếu thêm `campaign_id = NULL` (organic), cần đảm bảo `MetricsTool` và `SQLiteRepository` xử lý `LEFT JOIN` / `IS NOT NULL` đúng chuẩn.

---

**Trạng thái:** Đã dừng lại theo đúng yêu cầu. Mời bạn chọn **Phương án A** hoặc **Phương án B** để tiến hành bước tiếp theo.
