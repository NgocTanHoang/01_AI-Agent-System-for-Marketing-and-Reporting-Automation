# Hướng dẫn phát triển và triển khai

## Cấu trúc mã nguồn

| Đường dẫn | Trách nhiệm |
|---|---|
| [app.py](../app.py), [main.py](../main.py) | HTTP/SPA, điều phối web và batch CLI |
| [src/api/](../src/api/) | Run history, settings, quản trị tri thức và kiểm soát request |
| [src/core/](../src/core/) | Pipeline, agent, repository, KPI, report, tool registry, prompt và gateway LLM |
| [src/rag/](../src/rag/) | Parser, ingestion, lifecycle, retrieval, grounding, đánh giá và sao lưu |
| [config/](../config/) | Tham số pipeline, prompt và tri thức marketing |
| [frontend/](../frontend/) | SPA, REST client, SSE và kiểm tra trình duyệt |
| [tests/](../tests/), [benchmarks/](../benchmarks/) | Hồi quy backend, tích hợp và benchmark offline |
| [infra/](../infra/), [Makefile](../Makefile) | Docker, Nginx, readiness và lệnh vận hành |

Yêu cầu cài đặt nằm ở `requirements-core.txt` cho lõi, `requirements-web.txt` cho API, `requirements-worker.txt` cho batch và `requirements-dev.txt` cho kiểm thử. `requirements.txt` nạp cả web lẫn worker. Cài bằng Python 3.11 và dùng Node.js 20.19+ hoặc 22.12+ cho frontend. [Chạy nhanh](../README.md#chạy-nhanh-trên-windows)

## Cấu hình môi trường

Dùng [.env.example](../.env.example) làm mẫu. Biến tiến trình có ưu tiên, sau đó loader đọc `.env` rồi `.env.local` để điền các giá trị còn thiếu. Giữ khóa ngoài Git.

| Biến | Tác dụng |
|---|---|
| `CORE_DATABASE_URL` | Đường dẫn SQLite nghiệp vụ, nhận dạng path hoặc `sqlite:///…`. Khi bỏ trống, mặc định là `DATA_DIR/raw/marketing_intelligence.db`. Nếu đổi `DATA_DIR` để cô lập, đặt lại đường dẫn này nếu tệp env có giá trị ghim. |
| `DATA_DIR`, `LOGS_DIR` | Đường dẫn dữ liệu và nhật ký. Đường dẫn tương đối tính từ thư mục project. |
| `ENABLE_MOCK_LLM`, `DDGS_ENABLED` | Mock cho model và tìm kiếm web là hai công tắc độc lập. |
| `NVIDIA_NIM_API_KEY` / `NVIDIA_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `CEREBRAS_API_KEY` | Khóa cho provider tương ứng. Chuỗi lấy mục tiêu qua `LLM_PROVIDER_CHAIN` nếu đặt, hoặc thứ tự tích hợp sẵn theo loại tác vụ. Các biến model, base URL, RPM và timeout được giải quyết trong gateway/routing. |
| `RAG_V2_ENABLED` | Ghi đè mặc định `retrieval.rag_v2_enabled` trong `config/pipeline.json`. Một chỉnh sửa qua Settings có hiệu lực cao nhất trong tiến trình hiện tại. `retrieval_mode` và `final_top_k` chi phối truy xuất v2. |
| `CORS_ALLOW_ORIGINS`, `RATE_LIMIT_ENABLED` | Danh sách origin phân tách bằng dấu phẩy và công tắc giới hạn yêu cầu. |
| `SERVE_FRONTEND_DIST`, `REQUIRE_FRONTEND_DIST` | Bật phục vụ build qua FastAPI và yêu cầu `frontend/dist/index.html` trong readiness. Compose dùng Nginx nên backend không cần build cục bộ. |
| `ENABLE_VECTOR_HEALTHCHECK`, `HEALTHCHECK_URL` | Bật kiểm tra metadata Chroma đối với v1. Readiness kiểm các thành phần v2 khi bật v2. Probe web mặc định trỏ tới `/api/ready`. |
| `VITE_API_BASE_URL` | URL API tùy chọn khi phát triển. Bản build dùng URL cùng origin và Compose proxy `/api/` qua Nginx. |

[Loader](../src/config.py) · [Provider routing](../src/core/llm/routing.py) · [HTTP client](../frontend/src/api/api.js)

## Phát triển và mở rộng

- Khi phát triển, chạy `python -m uvicorn app:app --reload --host 127.0.0.1 --port 8000` tại gốc. Chạy `npm run dev` trong `frontend/`. Vite chuyển tiếp `/api` tới cổng 8000.
- Để thêm metric, khai báo ID, grain, trường đầu vào và trạng thái hỗ trợ trong `config/knowledge/metrics.yaml`. Đăng ký công thức và cập nhật `MetricsTool`, hợp đồng dashboard và test với giá trị biết trước nếu metric cần tính. Kiểm các ca null, mẫu số 0 và thiếu trường.
- Để thêm framework, khai báo taxonomy, trường tiên quyết, điều kiện áp dụng và quy tắc bỏ qua trong `config/knowledge/`. Kiểm prompt context ở cả câu hỏi chiến lược và tra cứu nhanh.
- Để sửa prompt, cập nhật `prompt_id`, phiên bản và biến được render trong `config/prompts/` cùng điểm gọi tương ứng. Xác thực đầu ra qua schema và test cả JSON hợp lệ, lỗi và fallback. [Registry tri thức](../src/core/knowledge/registry.py) · [Registry prompt](../src/core/prompts/registry.py)

## Xác nhận và benchmark

```powershell
.\venv\Scripts\python.exe -m compileall -q app.py main.py src tests
.\venv\Scripts\python.exe -m pytest -q
Push-Location frontend
npm run lint
npm run build
npx playwright install chromium
npm run test:workspace
Pop-Location
```

Pytest chuyển dữ liệu mặc định sang thư mục tạm trước khi import app. Fixture ghi DB sử dụng `tmp_path`. Kiểm tra trình duyệt dùng fixture API và bản build thực. Nếu đã cài trình duyệt Chromium tương thích, có thể đặt `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` thay cho bước tải trình duyệt. [Cô lập pytest](../tests/conftest.py) · [Kiểm tra trình duyệt](../frontend/tests/workspace.test.mjs)

Khi chạy benchmark thủ công, dùng một shell riêng và chỉ định dữ liệu cùng đường dẫn báo cáo tạm. Runner hiệu năng dùng Mock Mode, còn runner retrieval mặc định dùng corpus đóng băng và embedding hash offline.

```powershell
$benchDir = Join-Path ([System.IO.Path]::GetTempPath()) ("marketing-bench-" + [guid]::NewGuid().ToString("N"))
$env:DATA_DIR = Join-Path $benchDir "data"
$env:LOGS_DIR = Join-Path $benchDir "logs"
$env:CORE_DATABASE_URL = Join-Path $env:DATA_DIR "raw/marketing_intelligence.db"
$env:ENABLE_MOCK_LLM = "true"
$env:DDGS_ENABLED = "false"
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
.\venv\Scripts\python.exe benchmarks/performance/run_baseline.py --output (Join-Path $benchDir "perf.json")
.\venv\Scripts\python.exe -m src.rag.evaluation --output-json (Join-Path $benchDir "rag.json") --output-md (Join-Path $benchDir "rag.md")
```

Benchmark hiệu năng xác nhận nhánh hybrid đầy đủ hoàn tất đúng sáu agent. So sánh số đo trong cùng thiết lập và tách số đo Mock với độ trễ provider thật. [Runner hiệu năng](../benchmarks/performance/run_baseline.py) · [Runner RAG](../src/rag/evaluation.py)

## Vận hành

### Chuẩn bị RAG v2

Đặt đúng `DATA_DIR` rồi chạy `python -m src.rag.bootstrap --dry-run` để xem phạm vi. Chạy lại bỏ `--dry-run` khi muốn nạp tài liệu mẫu vào collection v2. Có thể dùng `--source-dir` và `--output-dir` để thử trên một kho riêng. Trên giao diện, upload và xuất bản tài liệu, kiểm tra đồng bộ rồi bật RAG v2. Khi cấu hình sẵn `RAG_V2_ENABLED=true`, hãy chuẩn bị kho trước khi health probe kiểm readiness. [Bootstrap](../src/rag/bootstrap.py)

Trong `config/pipeline.json`, đặt `retrieval.embedding_backend` thành `hash` hoặc `sentence_transformer`. `embedding_model` nhận đường dẫn model cục bộ hoặc ID model. Mặc định chỉ nạp từ cache. Dùng `embedding_allow_download: true` khi môi trường cho phép tải model. Khởi động lại backend sau khi thay đổi các giá trị hoặc chuẩn bị cache.

Semantic dùng collection riêng theo model để giữ đúng không gian vector. Sau khi chọn model, chạy bootstrap hoặc **Re-index** để xây collection semantic từ nguồn đã xuất bản. Khi thiếu model hoặc thư viện, backend dùng collection hash hiện có nếu đã được lập chỉ mục. Có thể xem backend embedding hiệu lực trong retrieval trace. [Cấu hình pipeline](../config/pipeline.json) · [Chọn dense index](../src/rag/dense_retriever.py)

### Kiểm tra, sao lưu và khôi phục

- `/api/health` cho chẩn đoán. `/api/ready` trả 503 khi các phần bắt buộc chưa sẵn sàng. Có thể gọi `python infra/healthcheck.py --mode web`. Dùng log backend và trace JSONL để theo lượt chạy. Lỗi provider và lỗi chỉ mục cần được kiểm tra riêng.
- Ngừng các lượt ghi trước khi sao lưu đồng nhất nhiều kho. CLI sao lưu SQLite, BM25 và tùy chọn Chroma kèm checksum. Lưu thêm raw corpus, report/trace và cấu hình theo chính sách vận hành vì chúng nằm ngoài tập nguồn mặc định của CLI. Bảo vệ khóa bằng hệ thống lưu bí mật riêng.
- Khôi phục thử vào thư mục rỗng và kiểm tra kết quả trước khi chuyển dữ liệu đang dùng. Ví dụ dưới đây dùng cách đặt đường dẫn mặc định của CLI. Nếu dùng DB tùy chỉnh ngoài layout, cần sao lưu tệp đó theo cấu hình thực tế.

```text
python -m src.rag.reliability backup --data-dir data --backup-dir <backup-dir> --include-chroma
python -m src.rag.reliability restore --backup-dir <backup-dir> --data-dir <empty-restore-dir>
python -m src.rag.reliability verify --data-dir <empty-restore-dir>
```

[Sao lưu và kiểm tra](../src/rag/reliability.py) · [Healthcheck](../infra/healthcheck.py)

### Docker Compose

Từ thư mục gốc, chuẩn bị `.env` và thư mục `data/` cùng `logs/` có quyền ghi cho user trong container. Compose gắn hai thư mục đó trực tiếp vào backend và worker, để SQLite, chỉ mục, lifecycle, báo cáo, state và log còn sau khi tạo lại container. Chạy một worker batch trên dữ liệu đã khởi tạo. Tránh chạy batch và web cùng ghi vào bộ state/artifact dùng chung.

```sh
docker compose -f infra/docker/docker-compose.yml config --quiet
docker compose -f infra/docker/docker-compose.yml up -d --build backend frontend
docker compose -f infra/docker/docker-compose.yml --profile batch run --rm worker
```

Nginx phục vụ SPA cổng 80. Backend có cổng 8000 và được Nginx gọi qua tên service `backend`. Makefile cung cấp `run`, `run-dev`, `run-prod` và `run-worker`. Trước khi mở cho người dùng thật, giới hạn cổng công khai và đặt xác thực, TLS, phân quyền ở lớp triển khai phù hợp. Ba cấu hình Compose đã qua `config`. Lần xác nhận này chưa chạy container vì Docker Engine không hoạt động. [Compose](../infra/docker/docker-compose.yml) · [Nginx](../infra/docker/nginx.conf) · [Giới hạn](KNOWN_LIMITATIONS.md)
