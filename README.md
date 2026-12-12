# AI Marketing Intelligence Platform

Ứng dụng hỗ trợ đội marketing và kinh doanh bán lẻ smartphone phân tích doanh thu, sản phẩm và chiến dịch. Người dùng đặt câu hỏi trong AI Workspace, kiểm tra bằng chứng, xem KPI và mở lại hoặc xuất báo cáo. Dữ liệu đi kèm phục vụ demo. Ngữ cảnh mặc định hướng đến bán lẻ smartphone và có prompt dành cho Di Động Việt.

## Kiến trúc

```text
React Workspace / Dashboard
         | REST + SSE
         v
FastAPI modular monolith ---- CLI batch (main.py)
         |
         v
CorePipelineService -> SQL SQLite / Vector RAG / Hybrid
         |               + DDGS khi bat va phu hop
         v
KPI tat dinh + Agent chuyen mon + LLM Gateway / Mock
         |
         v
Markdown, bieu do va JSON; run history SQLite; trace JSONL
```

- Bảng điều hành hiển thị doanh thu, số lượng, ASP, KPI proxy và các biểu đồ theo vùng, kênh, sản phẩm, chiến dịch.
- Workspace hỗ trợ phân tích nhanh hoặc đầy đủ, lựa chọn nguồn dữ liệu, mở lại phiên và xem tiến trình hoặc bằng chứng.
- Thư viện báo cáo hỗ trợ xem trước, ghim, tải Markdown và in bằng trình duyệt.
- Kho tri thức có upload, phiên bản, duyệt, xuất bản và làm mới chỉ mục. RAG v2 dùng Chroma, BM25 và hợp nhất thứ hạng RRF.
- Backend dùng Python 3.11, FastAPI, Pydantic, SQLite và SDK OpenAI-compatible. SPA dùng React 19, Vite 8, Tailwind CSS 3 và Chart.js. Có cấu hình Docker Compose cho API, Nginx và batch worker. [Kiến trúc](docs/ARCHITECTURE.md)

## Chạy nhanh trên Windows

Cần Python 3.11 và Node.js 20.19+ hoặc 22.12+. Chạy từ thư mục gốc.

```powershell
py -3.11 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
if (-not (Test-Path .env) -and -not (Test-Path .env.local)) {
    Copy-Item .env.example .env
}
Push-Location frontend
npm ci
npm run build
Pop-Location
```

**Mock Mode.** Đặt biến cho tiến trình dưới đây rồi mở [AI Workspace](http://127.0.0.1:8000). FastAPI tạo SQLite mẫu nếu tệp cấu hình chưa tồn tại. Mẫu cấu hình bật Mock Mode và tắt RAG v2.

```powershell
$env:ENABLE_MOCK_LLM = "true"
$env:DDGS_ENABLED = "false"
$env:RAG_V2_ENABLED = "false"
.\venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

**Live Mode.** Khai báo ít nhất một khóa provider trong môi trường cục bộ. Đặt `ENABLE_MOCK_LLM=false` rồi khởi động như trên hoặc tắt Mock Mode từ **Quản trị → Cấu hình hệ thống** trong tiến trình đang chạy. Gateway dùng chuỗi model/provider theo cấu hình và có fallback khi provider lỗi. DDGS là công tắc riêng. Chỉ bật RAG v2 sau khi có kho tri thức và chỉ mục phù hợp. [Hướng dẫn phát triển và triển khai](docs/DEVELOPER_AND_DEPLOYMENT_GUIDE.md)

## Xác nhận ngày 07/12/2026

| Kiểm tra | Kết quả |
|---|---|
| `compileall` và `pytest -q` | PASS, 217 ca pytest trên dữ liệu tạm |
| `npm run lint` và `npm run build` | PASS |
| `npm run test:workspace` | PASS, 2 ca, gồm các trang chính tại 1150×650, 1280×720 và 1440×900 |
| Benchmark mock trên Windows, Python 3.11.9 | SQL fast-track 5,52 giây và hybrid đầy đủ 3,62 giây, mỗi nhánh một mẫu. Lượt đầy đủ có 6 agent hoàn tất. Retrieval hybrid p95 44,20 ms trên 15 mẫu. |
| Benchmark RAG offline, embedding hash, 74 câu | Hybrid Track B đạt Recall@5 0,932, nDCG@5 0,904 và độ khớp nguồn citation 88,1%. Có 0/18 ca trả lời khi cần từ chối và 2/56 ca từ chối nhầm. |
| Smoke Live Mode | OpenRouter trả phản hồi với `used_mock=false`. DDGS trả kết quả cho cả ba truy vấn smoke. |

Số đo chỉ mô tả lần chạy cục bộ và corpus đánh giá. [Benchmark hiệu năng](benchmarks/performance/run_baseline.py) · [Corpus đánh giá RAG](benchmarks/rag/dataset.json) · [Giới hạn hiện tại](docs/KNOWN_LIMITATIONS.md)

## Tài liệu

- [Kiến trúc hệ thống](docs/ARCHITECTURE.md)
- [Hướng dẫn sử dụng](docs/USER_GUIDE.md)
- [Phát triển và triển khai](docs/DEVELOPER_AND_DEPLOYMENT_GUIDE.md)
- [Giới hạn hiện tại](docs/KNOWN_LIMITATIONS.md)
- [Giấy phép MIT](LICENSE)
