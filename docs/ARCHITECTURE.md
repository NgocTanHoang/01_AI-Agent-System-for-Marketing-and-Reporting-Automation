# Kiến trúc hệ thống

Backend là **modular monolith**. FastAPI và batch CLI dùng chung `CorePipelineService`. React chạy qua Vite khi phát triển, được FastAPI phục vụ khi có `frontend/dist`, hoặc chạy dưới Nginx trong Compose. Các lời gọi provider LLM và DDGS là I/O bên ngoài. Các lượt chạy web được điều phối bởi một tiến trình Python. [FastAPI](../app.py) · [Batch CLI](../main.py) · [Compose](../infra/docker/docker-compose.yml)

## Luồng đầu cuối

```text
[Workspace] -- POST /api/run-pipeline --> [FastAPI] -- 202 + run_id
                                             |
                                             v
                   [CorePipelineService: snapshot + KPI]
                        |             |             |
                    SQL SELECT     Vector          Hybrid
                        |         RAG v1/v2    SQL + Vector
                        +-------------+-------------+
                                      | + DDGS neu thich hop
                                      v
                       Agent nhanh / day du / vector
                                      |
                       LLM Gateway hoac deterministic fallback
                                      |
                       Chat / artifact / Markdown report
                                      |
                  SQLite memory + JSON dashboard/log + JSONL trace
                                      |
                          REST va SSE cho Workspace
```

1. `POST /api/run-pipeline` nhận `user_query`, `analysis_mode` và `data_source`. API trả `202`, pipeline khởi chạy thread nền. Khi còn một lượt đang chạy, API trả `409`. Lượt chạy đồng bộ dùng cùng trạng thái và khóa trong service của nó. Các endpoint SSE hiện hữu cung cấp trạng thái và nhật ký.
2. Repository đọc các bảng nghiệp vụ và router phân loại câu hỏi. Nhánh **SQL** dùng schema tham chiếu và truy vấn SELECT. Query lỗi có tối đa hai lần sửa qua model trước khi dùng SQL tĩnh. Với KPI bán hàng có thời gian hoặc vùng nhận diện được, pipeline dùng SELECT có tham số để lấy tập dữ liệu con, rồi tính KPI và tạo câu trả lời từ đúng tập đó. Chỉ số chi phí cần dữ liệu tương ứng với phạm vi.
3. Nhánh **Vector** dùng Chroma v1 khi tắt RAG v2. Với **RAG v2**, adapter dùng dense, BM25 hoặc hybrid, chọn theo metadata và áp dụng giới hạn top-k. Dense v2 mặc định dùng embedding hash và hỗ trợ Sentence Transformer với collection riêng theo model. Hybrid retrieval hợp nhất thứ hạng RRF, ưu tiên định danh và kỳ phù hợp, giới hạn theo nguồn và lọc phiên bản được xuất bản. **Hybrid ở cấp pipeline** kết hợp SQL với vector.
4. Router có thể bổ sung kết quả DDGS. Tri thức đi qua context budget, kiểm phiên bản/hash/citation và abstention. Khi có bằng chứng SQL hợp lệ, abstention tri thức không chặn phần định lượng. Với truy vấn ngoài thời kỳ dữ liệu, pipeline có nhánh trả lời thiếu dữ liệu. Hậu kiểm claim giới hạn trong tối đa sáu mệnh đề cấu trúc ghi vào trace.
5. Pipeline lưu kết quả phân tích, dashboard, agent logs và báo cáo trước khi công bố trạng thái hoàn tất. Báo cáo điều hành do `ReportExportTool` lắp ghép. Artifact tài liệu theo yêu cầu có prompt riêng. [Pipeline](../src/core/pipeline.py) · [Router](../src/core/router_agent.py) · [Retrieval gateway](../src/rag/runtime_adapter.py) · [Hybrid retriever](../src/rag/hybrid_retriever.py) · [Báo cáo](../src/core/reporting.py)

## Điều phối 6+1 agent

Router Agent chọn luồng và thu bằng chứng. Sáu agent chuyên môn gồm **Data Analyst**, **Market Research**, **Campaign Performance**, **Product Strategy**, **Creative Researcher** và **Insight Synthesizer**. Nhánh đầy đủ chạy năm agent phân tích song song bằng `asyncio.to_thread` rồi tổng hợp. Fast-track chạy Data Analyst. Nhánh vector phi KPI tập trung vào Creative Researcher và Insight Synthesizer. Yêu cầu tài liệu hoặc biểu đồ còn có bước Artifact Composer. Mã CrewAI ở `src/agents.py` và `src/tasks.py` là luồng cũ. Web và batch hiện gọi lõi qua LLM Gateway. [Agent hiện hành](../src/core/agents.py) · [Gateway](../src/core/llm/gateway.py)

## Marketing Domain Intelligence

Registry nạp công thức, metric, khái niệm, framework và quy tắc YAML. Nó xác định trường cần thiết, lựa chọn framework theo ngữ cảnh và gửi giới hạn dữ liệu vào prompt. KPI được tính trong Python trước khi model diễn giải.

| Trạng thái | Ví dụ và cách đọc |
|---|---|
| `SUPPORTED` | Doanh thu = tổng `units_sold × unit_price`. ASP = doanh thu ÷ số máy. |
| `PARTIALLY_SUPPORTED` / **proxy** | ROAS = doanh thu quy về chiến dịch ÷ ngân sách. ROI = (doanh thu quy về chiến dịch − ngân sách) ÷ ngân sách. Tỷ lệ chuyển đổi chia cho reach. Số này dùng ngân sách và grain hiện có. |
| `UNSUPPORTED` | AOV cần số đơn hàng. CTR/CPC cần click, impression hoặc thực chi. Lợi nhuận thật cần COGS và chi phí. Giao diện hiển thị N/A cho chỉ số thiếu. |

[Registry](../src/core/knowledge/registry.py) · [Knowledge YAML](../config/knowledge/) · [MetricsTool](../src/core/metrics.py) · [Prompt YAML](../config/prompts/)

## Dữ liệu và chỉ mục

| Kho | Cấu trúc và vai trò |
|---|---|
| SQLite nghiệp vụ | `sales` là lô bán theo SKU, vùng và thời gian. `sales.campaign_id` tham chiếu `marketing_campaigns.id`. `sales_performance` chứa tổng hợp SKU theo tháng. `social_sentiment` lưu tín hiệu theo từ khóa và `competitor_products` lưu thông tin đối thủ. |
| SQLite bộ nhớ | `learning_signals` gắn `run_id` và trạng thái xử lý. `run_history` lưu câu hỏi, thời gian, báo cáo, lỗi và ghim. |
| SQLite lifecycle | `knowledge_sources` và `knowledge_versions` là nguồn chuẩn. `knowledge_audit_logs` và `index_sync_records` theo dõi biến động và lỗi đồng bộ. Phiên bản đã xuất bản tiếp tục phục vụ khi có bản nháp mới. |
| Chroma và BM25 | `brand_knowledge` phục vụ v1. `marketing_knowledge_v2` là collection mặc định cho v2. BM25 lưu trong `bm25_index_v2.json`, có thể đối chiếu và xây lại từ lifecycle. |
| Artifact | `data/processed/report_*.md`, JSON trong `agent_traces/`, `pipeline_state.json` và `traces/traces.jsonl`. State manager có đường mở lại artifact cũ. |

[Schema nghiệp vụ](../src/init_db.py) · [Bộ nhớ](../src/memory.py) · [Lifecycle store](../src/rag/lifecycle_store.py) · [Đồng bộ chỉ mục](../src/rag/index_sync.py) · [Repository](../src/core/repository.py)

## Bảo mật, readiness và quan sát

- API kiểm payload bằng Pydantic, giới hạn một số tuyến ghi theo IP, gắn request ID, giới hạn CORS và lọc thông báo lỗi. Tuyến SQL động dùng kết nối SQLite chỉ đọc, lọc kiểu câu lệnh và đối tượng hệ thống. Upload kiểm tên tệp, định dạng và dung lượng. Nội dung truy xuất được đánh dấu là dữ liệu không tin cậy trước khi vào prompt.
- Log và chat được dọn thẻ nội bộ và JSON cấu trúc bị lẫn vào văn bản. SSE lọc trường nhạy cảm trước khi phát. JSONL trace lưu request ID, route, agent, tool, độ trễ và token ước tính. Chỉ số chi phí chưa phải số liệu tính tiền từ provider.
- `/api/health` trả HTTP 200 với `healthy` hoặc `degraded`. `/api/ready` trả 503 khi cấu hình hoặc kho bắt buộc chưa sẵn sàng. Probe kiểm schema SQLite, metadata collection Chroma, lifecycle và BM25 khi áp dụng. Thiếu build frontend chỉ chặn readiness khi `REQUIRE_FRONTEND_DIST=true`. Kiểm readiness không gọi model để xác nhận khóa hoặc quota.
- Các trang Nghiệp vụ và Quản trị là nhóm điều hướng. Backend chưa có đăng nhập, RBAC hoặc cách ly tenant. [API](../app.py) · [Giới hạn](KNOWN_LIMITATIONS.md) · [Healthcheck CLI](../infra/healthcheck.py)
