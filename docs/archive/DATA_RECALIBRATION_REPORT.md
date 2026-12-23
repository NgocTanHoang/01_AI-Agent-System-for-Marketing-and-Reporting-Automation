# Báo cáo Hiệu chỉnh Dữ liệu & Chuẩn hóa Công thức (Option B + A)

**Ngày thực hiện:** 2026-12-03  
**Phạm vi:** Hiệu chỉnh quy mô dữ liệu bán lẻ smartphone trong `src/init_db.py`, tách bạch doanh thu phân bổ trong `src/core/metrics.py`, và Việt hóa đồng bộ mô tả `CTR`/`CPC` trong `src/core/utils/dashboard_builder.py`. Không chạm vào `data/chromadb/`, `data/knowledge_lifecycle.db`, `data/memory.db`, hoặc `.env`.

---

## 1. Sao lưu an toàn trước khi re-seed
- **Tệp sao lưu:** `data/backups/marketing_intelligence_pre_opt_b.db`
- **Kích thước:** `5.627.904` bytes
- **SHA-256 (khớp 100% giữa bản gốc và bản sao lưu):**  
  `5549250b5473d91db3f7fbfdd7a1da9f0bad7ab68e9fc8f6f835079a8772a11e`

---

## 2. Bảng đối chiếu số liệu Trước vs Sau

| Chỉ số | Trước (Legacy DB) | Sau (Recalibrated DB) | Mục tiêu thiết kế |
|---|---:|---:|---|
| Tổng số dòng `sales` | `35.876` | `38.459` | Bao gồm cả Paid & Organic |
| Tổng số dòng `sales_performance` | `375` | `425` | Tổng hợp đầy đủ theo tháng |
| Khoảng thời gian | `2024-07-20 → 2026-07-06` | `2024-07-20 → 2026-07-06` | Cố định 2 năm (717 ngày) |
| Tổng sản lượng bán (`units_sold`) | `2.592.024` máy | **`214.877`** máy | `160.000 – 250.000` máy |
| Tổng doanh thu toàn chuỗi (`total_revenue`) | `59.547,55 tỷ VND` | **`4.792,17 tỷ VND`** (`4,79 nghìn tỷ`) | `3.500 – 5.500 tỷ VND` |
| ASP (Giá bán trung bình) | `22.973.380 VND` | **`22.301.900 VND`** | `~20 – 23 triệu VND` |
| Doanh thu phân bổ quảng cáo (`attributed_revenue`) | `59.547,55 tỷ VND` (100%) | **`3.197,58 tỷ VND`** (`66,73%`) | Tách bạch khỏi Organic |
| Doanh thu tự nhiên (`organic_revenue`, `campaign_id = NULL`) | `0 VND` (`0%`) | **`1.594,59 tỷ VND`** (`33,27%` doanh thu; **`35,71%`** sản lượng) | `35% – 50%` tổng doanh số |
| Tổng ngân sách chiến dịch (`total_budget`) | `137,23 tỷ VND` | **`181,94 tỷ VND`** | Tỷ lệ chi tiêu hợp lý |
| CPA thực tế trên đơn Paid (`total_budget / paid_units`) | `52.941 VND` | **`1.317.102 VND`** | `1.100.000 – 2.500.000 VND` |
| **ROAS (Proxy)** (`attributed_revenue / total_budget`) | `433.94x` | **`17.57x`** | `8x – 20x` |
| **ROI (Proxy)** (`(attributed_revenue - budget) / budget`) | `432.94x` | **`16.57x`** | Khớp chuẩn attribution |
| Sai lệch từng tháng (`sales` vs `sales_performance`) | `25` tháng lệch | **`0` tháng lệch** | Khớp 100% theo `month_period` |
| Mô tả `CTR` & `CPC` trên Dashboard | Tiếng Anh (`"UNSUPPORTED because..."`) | **100% Tiếng Việt** | Đồng bộ ngôn ngữ UI |

---

## 3. Tóm tắt thay đổi mã nguồn
1. **`src/init_db.py`:**
   - Cố định cửa sổ mô phỏng `2024-07-20 → 2026-07-06` (`seed=42`).
   - Hiệu chỉnh `cpc` (`8.000 – 18.000 VND`), `base_spend` (`2,2M–5,8M` kênh chính; `700k–1,8M` kênh phụ), và `cvr` (`0,6%–1,1%` kèm làm tròn xác suất) để CPA đạt `1,32 triệu VND/máy` và ROAS proxy đạt `17.57x`.
   - Bổ sung các dòng bán hàng Organic (`campaign_id = None`, chiếm `35,71%` sản lượng).
   - Ghi `sales.launch_date = date_str` khớp chính xác `month_period` trong `sales_performance`.
   - Tính `marketing_campaigns.roi` dựa trên doanh thu phân bổ thực tế `(attributed_rev - spend) / spend`.
2. **`src/core/metrics.py`:**
   - Tách rõ `total_revenue`, `attributed_revenue` (chỉ tính `campaign_id IS NOT NULL`, giữ fallback tương thích ngược cho snapshot unit test tối giản không có cột `campaign_id`), và `organic_revenue`.
   - Tính `roas_proxy = attributed_revenue / total_spend` và `roi_proxy = (attributed_revenue - total_spend) / total_spend`.
3. **`src/core/utils/dashboard_builder.py`:**
   - Việt hóa mô tả `CTR` (`"Không hỗ trợ: dữ liệu hiện tại thiếu cột clicks và impressions."`) và `CPC` (`"Không hỗ trợ: dữ liệu hiện tại thiếu cột clicks và chi phí quảng cáo thực chi."`).
   - Cập nhật mô tả `ROI (Proxy)` phản ánh đúng công thức phân bổ đơn chạm.

---

## 4. Kết quả kiểm thử & xác minh trực quan
- `.\venv\Scripts\python.exe -m compileall -q app.py main.py src tests`: **PASS (`EXIT=0`)**.
- `.\venv\Scripts\python.exe -m pytest -q`: **PASS (`207 passed`)** — không cần sửa bất kỳ bài test nào.
- `npm run lint` & `npm run build` (`frontend/`): **PASS (`0 errors, 0 warnings`, `EXIT=0`)**.
- **Kiểm tra trực quan trên trình duyệt (`http://127.0.0.1:8000`, Run `#1b649708`):**
  - `Overview`: hiển thị `Doanh thu: 4,79 nghìn tỷ VND`, `Số lượng bán: 214,877` (`ASP: 22,301,900 VND`), `Lợi nhuận (Proxy): 4,61 nghìn tỷ VND`, `ROAS (Proxy): 17.57x`, `ROI (Proxy): 16.57x`, và mô tả `CTR`/`CPC` 100% tiếng Việt.
  - `Analytics`: hiển thị `4,79 nghìn tỷ VND`, `ASP: 22,30 triệu VND`, `ROAS: 17.57x`, `AOV: N/A (Unsupported)`, và 7 biểu đồ Chart.js render sạch sẽ không lỗi console.
