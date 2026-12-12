# PHASE 3 — MILESTONE 6: TECHNICAL DESIGN & IMPLEMENTATION PLAN
## RAG v2 Production Integration & End-to-End Agent Pipeline

**Ngày lập tài liệu:** 2026-12-03  
**Trạng thái:** Technical Design & Implementation Plan — Chờ phê duyệt trước khi viết code tích hợp  
**Định vị sản phẩm:** General Marketing Intelligence Platform  
**Tiền đề:** Toàn bộ Phase 2 (M0–M4) đã được nghiệm thu và đóng chính thức (`154/154 pytest PASS`, `rag_v2_enabled = False`, `brand_knowledge = 43`). Milestone 6 là cầu nối tích hợp RAG v2 vào `CorePipelineService` + REST/SSE để chuẩn bị cho giao diện Web ở Milestone 7.

---

## 1. Bối cảnh & Kết quả Khảo sát Mã nguồn (Repository Inspection Summary)

Qua kiểm tra trực tiếp mã nguồn vận hành hiện tại (`src/config.py`, `src/core/pipeline.py`, `src/core/router_agent.py`, `src/core/tool_registry.py`, `src/core/agents.py`, `src/core/schemas.py`, `src/core/schemas_agents.py`, `src/core/utils/dashboard_builder.py`, `src/core/utils/state_manager.py`, `app.py`, `src/rag/service.py`):

| Thành phần hiện tại | Trạng thái & Hành vi quan sát được | Điểm cần tích hợp trong Milestone 6 |
|---|---|---|
| [src/config.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/config.py) | `DEFAULT_PIPELINE_SETTINGS["retrieval"]` đã khai báo `rag_v2_enabled: False`, `collection_name: "marketing_knowledge_v2"`, `bm25_index_filename: "bm25_index_v2.json"`, `retrieval_mode: "hybrid"`, `rrf_k: 60`, `dense_weight: 0.5`, `bm25_weight: 0.5`, `max_chunks_per_source: 2`, `allow_partial_degradation: True`. | Dùng làm cấu hình nền duy nhất; mặc định vẫn giữ `rag_v2_enabled = False` trên production. |
| [src/core/pipeline.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/pipeline.py) | `CorePipelineService.run_pipeline_sync()` chạy `compute_metrics` $\rightarrow$ `_gather_evidence_with_retry()` $\rightarrow$ optional `web_search` $\rightarrow$ `build_runtime_domain_context()` $\rightarrow$ fast-track (`Data Analyst Agent`) hoặc 5 agent song song + `Insight Synthesizer Agent` $\rightarrow$ `export_report` $\rightarrow$ `build_dashboard`. | Hiện tại tất cả 6 agent dùng chung một chuỗi `routed_context` thô. Cần thay bằng điều phối qua `RetrievalGateway` + **Agent-Scoped Evidence & Context Budget**, và kiểm chứng claim sau sinh báo cáo. |
| [src/core/router_agent.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/router_agent.py) | `MarketingRouterAgent` chọn `sql` / `vector` / `hybrid`; `_search_vector()` gọi `tool_registry.execute("vector_search", ...)` và nhận lại một chuỗi `str` từ `BrandKnowledgeDB` legacy. | Khi `rag_v2_enabled=True`, `vector_search` / `knowledge_search` phải trả về evidence có `citation_id`, `source_id`, `abstention`, `retrieval_trace` mà không rải `if rag_v2_enabled:` vào `router_agent.py`. |
| [src/core/tool_registry.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/tool_registry.py) | Đang đăng ký 6 tool (`sql_query`, `compute_metrics`, `evaluate_formula`, `vector_search`, `web_search`, `export_report`) với `ToolPermission` và timeout guard. | Giữ `vector_search` tương thích ngược 100%, đồng thời đăng ký thêm tool **`knowledge_search`** (`ToolPermission.VECTOR_READ`) cho truy xuất RAG v2 có cấu trúc. |
| [src/core/agents.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/agents.py) & [schemas_agents.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/schemas_agents.py) | 6 agent trả về Pydantic v2 (`AnalysisResult`, `MarketResearchResult`, `CampaignAnalysisResult`, `ProductStrategyResult`, `CreativeResearchResult`, `FinalInsightReport`) với `evidence_refs`, `missing_information`, `applied_frameworks`. | Bổ sung trường tùy chọn `citation_ids` và `abstention_status` trên `BaseAgentStructuredOutput`; truyền lát cắt ngữ cảnh đúng `KnowledgeType` cho từng agent. |
| [app.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/app.py), [schemas.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/schemas.py) | Cung cấp REST (`/api/health`, `/api/run-pipeline`, `/api/pipeline-status`, `/api/dashboard-data`, `/api/reports`, `/api/report/{id}`) và SSE (`/api/stream/pipeline-status`, `/api/stream/agent-logs`). | Bổ sung trường additive (`citations`, `abstention`, `retrieval_trace`) vào `DashboardData`/`PipelineState`; thêm **SSE Sanitization Boundary** trước `_sse_frame()` để chặn lộ prompt/secret. |

---

## 2. Sơ đồ Luồng Dữ liệu Đầu-Cuối (End-to-End Architecture)

```mermaid
flowchart TD
    Q["User Query (REST /api/run-pipeline or CLI)"] --> P["CorePipelineService"]
    P --> R["MarketingRouterAgent (sql / vector / hybrid)"]
    R --> SQL["SQLite + MetricsTool (Deterministic KPIs)"]
    R --> GW["RetrievalGateway (Centralized rag_v2_enabled Flag)"]

    GW -->|"rag_v2_enabled = False (Default)"| V1["Legacy BrandKnowledgeDB (brand_knowledge: 43)"]
    GW -->|"rag_v2_enabled = True"| V2["KnowledgeRAGService (marketing_knowledge_v2 + BM25 + Registry)"]

    V2 --> GATE["Entity-Absent & Temporal Relevance Gate"]
    GATE --> CTX["ContextBudgetManager (Token Cap + Dedup + CIT-IDs)"]

    SQL --> SLICE["Agent-Scoped Context Builder (per KnowledgeType)"]
    V1 --> SLICE
    CTX --> SLICE

    SLICE --> AG["6 Structured Agents / Fast-Track Data Analyst"]
    AG --> VER["Post-Generation CitationValidator & AbstentionEvaluator"]
    VER --> REP["FinalInsightReport + ReportExportTool"]
    REP --> DASH["DashboardData (Additive citations / abstention / trace)"]
    DASH --> SSE["Sanitized SSE (/api/stream/pipeline-status, /api/stream/agent-logs)"]
    SSE --> UI["React Frontend (Milestone 7 Ready)"]
```

---

## 3. Kiến trúc Điều phối Feature Flag Tập trung & Tích hợp `ToolRegistry` / Agents

### 3.1. Điểm điều phối tập trung: `RetrievalGateway` (`src/rag/runtime_adapter.py`)

Thay vì rải `if rag_v2_enabled:` ở nhiều module (`pipeline.py`, `router_agent.py`, `agents.py`, `app.py`), toàn bộ quyết định v1 vs v2 đi qua **một lớp duy nhất** là `RetrievalGateway`:

- **Thứ tự phân giải cờ `rag_v2_enabled`:**
  1. Tham số tường minh truyền vào `RetrievalGateway(rag_v2_enabled=...)` (phục vụ test Dual-Flag).
  2. Biến môi trường `RAG_V2_ENABLED` (`true`/`false`, nếu được đặt).
  3. Cấu hình `settings["retrieval"]["rag_v2_enabled"]` từ `load_pipeline_settings()` (mặc định **`False`**).
- **Hợp đồng đầu ra thống nhất (`UnifiedRetrievalBundle`):**
  - `engine: Literal["rag_v1", "rag_v2"]`
  - `formatted_context: str` (chuỗi văn bản có gắn nhãn `[CIT-xxx | source_id]` khi chạy v2)
  - `citations: list[dict[str, Any]]` & `invalid_citations: list[dict[str, Any]]`
  - `abstention: dict[str, Any] | None` (`status`, `can_answer`, `reason_codes`, `missing_information`, `recommended_next_action`)
  - `retrieval_trace: dict[str, Any] | None` (`retrieval_mode`, `selected_knowledge_types`, `selected_domains`, `candidate_counts`, `execution_duration_ms`, `degraded`)
  - `degraded: bool` & `warnings: list[str]`

### 3.2. Tích hợp vào `ToolRegistry` (`src/core/tool_registry.py`)

1. **Giữ nguyên `vector_search` (100% Backward-Compatible):**
   - Handler `_run_vector(VectorSearchInput)` gọi `RetrievalGateway.search_legacy_compatible(...)`:
     - Khi `rag_v2_enabled=False`: gọi `BrandKnowledgeDB.search(...)` y như hiện tại.
     - Khi `rag_v2_enabled=True`: gọi `KnowledgeRAGService.query_grounded_with_trace(...)` và trả về `formatted_context` (chuỗi `str` tương thích `RouteEvidence.vector_evidence`), đồng thời lưu `citations`, `abstention`, `retrieval_trace` vào `ToolExecutionResult.metadata`.
2. **Đăng ký tool mới `knowledge_search` (`ToolPermission.VECTOR_READ`):**
   - Input schema `KnowledgeSearchInput`: `query`, `knowledge_types: list[str] | None`, `domains: list[str] | None`, `retrieval_mode: Literal["hybrid", "dense", "bm25"] = "hybrid"`, `is_simple_lookup: bool = False`, `available_data_fields: list[str] | None = None`, `benchmark_context: dict[str, str] = {}`, `claims: list[str] | None = None`, `top_k: int = 5`.
   - Trả về `UnifiedRetrievalBundle` dạng `dict` đã validate Pydantic.

### 3.3. Bảng Phân bổ `KnowledgeType` & Token Budget theo Từng Agent

Mỗi agent chỉ nhận đúng lát cắt tri thức thuộc phạm vi chuyên môn (khi `rag_v2_enabled=True`), tránh nhiễu ngữ cảnh chéo:

| Vai trò | `KnowledgeType` được phép truy xuất | Nguồn kết hợp | Token Budget Tối đa |
|---|---|---|---|
| **MarketingRouterAgent** | Phân loại intent ban đầu (`CONCEPT`, `CASE_STUDY`, `BEST_PRACTICE`, `PRINCIPLE`) | `knowledge_search` / `sql_query` | `800` tokens |
| **Data Analyst Agent** | `FORMULA`, `METRIC`, `DECISION_RULE`, `CONCEPT`, `TERMINOLOGY` | `MetricsTool` + `evaluate_formula` + SQLite | `1,200` tokens |
| **Market Research Agent** | `BENCHMARK`, `PRINCIPLE`, `CASE_STUDY`, `METHODOLOGY` | `web_search` (`DDGS`) + RAG v2 | `1,200` tokens |
| **Campaign Performance Agent** | `DECISION_RULE`, `BENCHMARK`, `METRIC`, `FORMULA`, `CASE_STUDY` | Campaign SQLite + `MetricsTool` + RAG v2 | `1,200` tokens |
| **Product Strategy Agent** | `FRAMEWORK`, `CASE_STUDY`, `CONCEPT`, `BEST_PRACTICE` | Product SQLite + RAG v2 | `1,200` tokens |
| **Creative Researcher Agent** | `BEST_PRACTICE`, `FRAMEWORK`, `CASE_STUDY`, `TERMINOLOGY` | Brand playbooks (`PUBLISHED`) + `web_search` | `1,200` tokens |
| **Insight Synthesizer Agent** | Tổng hợp đa nguồn đã qua kiểm định (`FRAMEWORK`, `DECISION_RULE`, `CASE_STUDY`, `BENCHMARK`) | Đầu ra có cấu trúc của 5 agent + Verified Citations | `2,200` tokens |

---

## 4. Quản lý Context Budget, Luồng Citation, Entity-Absent Gate & Failure Handling

### 4.1. Context Budget Manager (`src/rag/context_budget.py`)

- **Ước lượng token không phụ thuộc thư viện ngoài:** `estimate_tokens(text) = max(1, math.ceil(len(text) / 3.8))` (phù hợp hỗn hợp tiếng Việt có dấu & tiếng Anh).
- **Ưu tiên & Chống trùng lặp (Prioritization & Deduplication):**
  1. **Tier 1 (Ưu tiên cao nhất):** Tri thức tất định từ Registry (`FORMULA`, `METRIC`, `DECISION_RULE`, `BENCHMARK` đã verify).
  2. **Tier 2:** Các chunk `PUBLISHED` từ Hybrid RRF có điểm cao nhất, loại trùng theo `(source_id, chunk_id, content_hash)` và giới hạn `max_chunks_per_source = 2`.
  3. **Tier 3:** Ngữ cảnh bổ trợ phụ; tự động cắt ở ranh giới chunk hoàn chỉnh (không cắt cụt giữa ID trích dẫn).
- **Bảo toàn `citation_id` / `source_id` xuyên suốt:**
  - Mỗi đoạn evidence đưa vào prompt agent mang định dạng chuẩn `[CIT:<citation_id> | source:<source_id> | status:<verification_status>] <content>`.
  - `CorePipelineService` ánh xạ `citation_ids` hợp lệ từ `RetrievalBundle` vào `BaseAgentStructuredOutput.citation_ids` / `evidence_refs`, rồi truyền tiếp vào `FinalInsightReport`, `ReportExportTool` và `DashboardData`.

### 4.2. Giải pháp cho Hạn chế M4 — Entity-Absent Gate & Post-Generation Claim Check

Để khắc phục hạn chế đã ghi nhận tại Milestone 4 (câu hỏi về thực thể không tồn tại như `TET2024FIX`, `Q4 2027` không bị chặn khi `claims=None`):

1. **Pre-Answer Entity-Absent & Temporal Relevance Gate (`src/rag/abstention.py`):**
   - Trích xuất từ truy vấn: (a) mã/định danh riêng (chuỗi viết hoa/số như `TET2024FIX`, `VOUCHER2023LEGACY`, `Z99FLASH`, `LLM_SPEC_425`, tên model tương lai như `S28`), (b) mốc năm/quý tương lai hoặc cụ thể (như `2027`, `2028`, `Q4 2027`), và (c) từ khóa nội dung chuẩn hóa (`DualTokenizer`).
   - Nếu truy vấn chứa mã/định danh riêng hoặc mốc năm cụ thể mà **không xuất hiện** trong bất kỳ chunk `PUBLISHED` nào trả về (và không thuộc ca `CONFLICTING_EVIDENCE`), `AbstentionEvaluator` trả về `AbstentionStatus.INSUFFICIENT_EVIDENCE` (`reason_codes=["QUERY_ENTITY_ABSENT_IN_EVIDENCE"]`, `can_answer=False`).
   - *Ràng buộc kiểm định:* Sau khi cài đặt Gate, bắt buộc chạy lại bộ 74 câu đóng băng M4 để xác nhận `Abstention Recall` tăng mà **không làm tăng `False Abstention Rate`** trên các câu `answerable`.
2. **Post-Generation Structured Claim Verification (`src/core/pipeline.py`):**
   - Sau khi các agent (hoặc `Insight Synthesizer Agent`) sinh `verified_observations` / `strategic_conclusions`, `CorePipelineService` truyền trực tiếp danh sách claim thực tế này vào `CitationValidator.validate(..., claims=...)` (thay vì `claims=None`), bảo đảm mọi kết luận cuối cùng đều được đối chiếu bằng chứng trước khi xuất `FinalInsightReport`.

### 4.3. Failure Handling Có giới hạn (Bounded Degradation)

| Tình huống lỗi | Hành vi hệ thống (Cấm bịa đặt câu trả lời) | Trạng thái trả về |
|---|---|---|
| ChromaDB lỗi / chưa có collection, BM25 hoạt động | Chuyển sang `bm25`-only, gắn `degraded=True` + warning tường minh | `PARTIAL_EVIDENCE` hoặc `SUFFICIENT_EVIDENCE` (có cảnh báo `degraded`) |
| BM25 hỏng / thiếu file, ChromaDB hoạt động | Chuyển sang `dense`-only, gắn `degraded=True` + warning tường minh | Có cảnh báo `degraded` |
| Cả ChromaDB & BM25 lỗi hoặc chưa bootstrap | Từ chối an toàn (`can_answer=False`, `RETRIEVAL_BACKEND_UNAVAILABLE`); **tuyệt đối không fallback sang sinh văn bản thiếu evidence** | `INSUFFICIENT_EVIDENCE` |
| Timeout từ `ToolRegistry` (`knowledge_search`) | Ghi nhận `timeout_error` vào `missing_information`, pipeline hoàn tất an toàn với thông báo thiếu bằng chứng | `INSUFFICIENT_EVIDENCE` / `PARTIAL_SUCCESS` |

---

## 5. Hợp đồng REST API & SSE (Additive, Backward-Compatible & Security)

Tất cả thay đổi trên [src/core/schemas.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/schemas.py), [src/core/schemas_agents.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/schemas_agents.py), [src/core/reporting.py](file:///d:/01_Projects_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/reporting.py) và [app.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/app.py) đều là **additive (tùy chọn với giá trị mặc định rỗng/None)** để UI React hiện tại và toàn bộ test hợp đồng cũ không bị vỡ:

1. **`DashboardData` & `PipelineState` (`src/core/schemas.py`):**
   - Thêm các trường tùy chọn:
     - `citations: list[dict[str, Any]] = Field(default_factory=list)` (chỉ chứa `citation_id`, `source_id`, `source_title`, `source_type`, `verification_status`, `retrieval_method`, `retrieval_rank`, `evidence_origin` — không chứa đường dẫn cục bộ nhạy cảm).
     - `abstention: dict[str, Any] | None = None` (`status`, `can_answer`, `reason_codes`, `missing_information`, `recommended_next_action`).
     - `retrieval_trace: dict[str, Any] | None = None` (`engine`, `retrieval_mode`, `selected_knowledge_types`, `selected_domains`, `degraded`, `execution_duration_ms`).
2. **`BaseAgentStructuredOutput` (`src/core/schemas_agents.py`):**
   - Thêm `citation_ids: list[str] = Field(default_factory=list)` và `abstention_status: str | None = None`.
3. **`ReportExportTool` (`src/core/reporting.py`):**
   - Giữ nguyên 100% 11 tiêu đề `##` bắt buộc hiện có; chỉ nối thêm mục phụ `## Verified Evidence & Citations` ở cuối khi `citations` hoặc `abstention` được cung cấp.
4. **REST `/api/health` & SSE Sanitization Boundary (`app.py`):**
   - `/api/health`: bổ sung `"retrieval": {"rag_v2_enabled": ..., "collection_name": ..., "bm25_index_exists": ..., "lifecycle_db_exists": ...}`.
   - `/api/stream/pipeline-status` & `/api/stream/agent-logs`: mọi payload trước khi gọi `_sse_frame()` đều đi qua `_sanitize_sse_payload()`, gọi `sanitize_structured_payload()` + `redact_sensitive_text()` từ `src/core/utils/redaction.py`, đồng thời loại bỏ triệt để các khóa `system_prompt`, `user_prompt`, `raw_prompt`, `api_key`, `secret`, `token`, `password`.

---

## 6. Phương án Bootstrap / Seed Dữ liệu An toàn cho `marketing_knowledge_v2`

- Cung cấp script CLI opt-in tường minh **`src/rag/bootstrap.py`** (`.\venv\Scripts\python.exe -m src.rag.bootstrap --source-dir data/raw/marketing_content`), **tuyệt đối không tự động chạy** khi FastAPI khởi động hoặc import module.
- Quy trình chạy:
  1. Kiểm tra an toàn: từ chối nếu collection đích là `brand_knowledge` hoặc `good_reports`; ghi nhận trước số lượng chunk của `brand_knowledge` (nếu tồn tại).
  2. Đọc **read-only** các tệp `.txt`/`.md` trong `data/raw/marketing_content/`.
  3. Nạp qua `KnowledgeLifecycleService` vào `data/knowledge_lifecycle.db` $\rightarrow$ `submit_for_review` $\rightarrow$ `verify_source` $\rightarrow$ `publish_source` (idempotent theo `content_hash`).
  4. Đồng bộ ra collection `marketing_knowledge_v2` và `data/chromadb/bm25_index_v2.json` qua `KnowledgeIndexSynchronizer`.
  5. Xác minh lại `brand_knowledge` vẫn giữ nguyên `43` chunks; hỗ trợ `--output-dir` để chạy trong `tmp_path` và `--dry-run` để kiểm tra trước khi ghi.

---

## 7. Danh sách File Dự kiến, Chiến lược Kiểm thử Dual-Flag & Rollback

### 7.1. Danh sách File Tạo mới & Chỉnh sửa (Khi triển khai Milestone 6)

| Phân loại | Đường dẫn dự kiến | Vai trò |
|---|---|---|
| **Tạo mới** | `src/rag/runtime_adapter.py` | `RetrievalGateway`, `UnifiedRetrievalBundle`, phân giải `rag_v2_enabled` tập trung. |
| **Tạo mới** | `src/rag/context_budget.py` | `ContextBudgetManager`, ước lượng token VI/EN, ưu tiên & chống trùng lặp giữ nguyên `CIT-ID`. |
| **Tạo mới** | `src/rag/bootstrap.py` | CLI bootstrap an toàn & idempotent vào `marketing_knowledge_v2` + `bm25_index_v2.json`. |
| **Tạo mới** | `tests/unit/test_rag_runtime_adapter.py` | Unit test cho `RetrievalGateway`, `knowledge_search`, bounded failure handling. |
| **Tạo mới** | `tests/unit/test_context_budget_and_entity_gate.py` | Unit test cho `ContextBudgetManager`, Entity-Absent Gate, và SSE sanitizer. |
| **Tạo mới** | `tests/integration/test_pipeline_rag_v2_dual_flag_e2e.py` | Integration & E2E Mock Mode test chạy trên cả 2 trạng thái `rag_v2_enabled=False` và `True` trong `tmp_path`. |
| **Chỉnh sửa** | [src/core/tool_registry.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/tool_registry.py) | Nối `vector_search` qua `RetrievalGateway` + thêm `knowledge_search`. |
| **Chỉnh sửa** | [src/core/router_agent.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/router_agent.py) | Nhận `RetrievalGateway`, giữ nguyên hành vi cũ khi `rag_v2_enabled=False`. |
| **Chỉnh sửa** | [src/core/pipeline.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/pipeline.py) | Cấp lát cắt evidence theo agent, kiểm chứng claim sau sinh, gắn `citations`/`abstention`/`retrieval_trace`. |
| **Chỉnh sửa** | [src/core/agents.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/agents.py) & [schemas_agents.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/schemas_agents.py) | Truyền `citation_ids` / `abstention_status` (additive). |
| **Chỉnh sửa** | [src/core/schemas.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/schemas.py), [dashboard_builder.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/utils/dashboard_builder.py), [reporting.py](file:///d:/01_Projects_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/reporting.py) | Trường additive cho `DashboardData`, `PipelineState`, và mục phụ trích dẫn ở Report. |
| **Chỉnh sửa** | [src/rag/abstention.py](file:///d:/01_Projects_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/abstention.py) & [app.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/app.py) | Entity-Absent Gate trong `abstention.py`; `/api/health` retrieval status + SSE sanitizer trong `app.py`. |

### 7.2. Chiến lược Kiểm thử Dual-Flag & Rollback

1. **Chế độ `rag_v2_enabled = False` (Regression RAG v1):**
   - Chạy toàn bộ `154` test hiện có + E2E Mock Mode xác nhận `CorePipelineService` chạy qua `BrandKnowledgeDB`, không đụng `knowledge_lifecycle.db`, không vỡ contract UI/API hiện tại.
2. **Chế độ `rag_v2_enabled = True` (E2E Mock Mode với RAG v2 trên `tmp_path`):**
   - Bootstrap corpus vào `tmp_path`, bật `ENABLE_MOCK_LLM=true` + `rag_v2_enabled=True`:
     - Kiểm tra cả Fast-track (`Data Analyst Agent`) và luồng đầy đủ 6 agent song song.
     - Kiểm tra từng agent chỉ nhận đúng `KnowledgeType` được cấp phép và tuân thủ token budget.
     - Kiểm tra lan truyền `citation_id` từ `KnowledgeRAGService` $\rightarrow$ `Agent` $\rightarrow$ `Report` $\rightarrow$ `DashboardData` $\rightarrow$ `/api/stream/pipeline-status` & `/api/stream/agent-logs`.
     - Kiểm tra Entity-Absent Gate (chặn `TET2024FIX` / `Q4 2027`) + chạy lại bộ 74 câu M4 xác nhận không hồi quy `False Abstention`.
     - Kiểm tra SSE Sanitization: tiêm chuỗi secret/prompt giả lập vào log/state và xác nhận SSE frame không chứa secret hay raw internal prompt.
     - Kiểm tra Degradation: mô phỏng ChromaDB lỗi / cả 2 backend lỗi và xác nhận hệ thống từ chối an toàn thay vì bịa đặt.
3. **Chiến lược Rollback:**
   - Chỉ cần đặt `rag_v2_enabled: false` (hoặc `RAG_V2_ENABLED=false`) để quay về RAG v1 ngay lập tức mà không cần migrate dữ liệu; `brand_knowledge` (`43` chunks) luôn nguyên vẹn.

---

## 8. Tiêu chí Nghiệm thu Cụ thể cho Milestone 6 (Acceptance Criteria)

1. Điểm điều phối `rag_v2_enabled` tập trung tại `RetrievalGateway` (`src/rag/runtime_adapter.py`), mặc định trên production vẫn là `False`.
2. `ToolRegistry` (`vector_search` tương thích ngược + `knowledge_search` mới) và 6+1 agent tích hợp đầy đủ, mỗi agent chỉ nhận `KnowledgeType` phù hợp trong giới hạn token budget.
3. `citation_id` / `source_id` và `abstention_decision` truyền thông suốt tới `FinalInsightReport`, `DashboardData`, và SSE; Entity-Absent Gate xử lý được câu hỏi thực thể không tồn tại mà không làm hồi quy kết quả M4.
4. SSE streams đi qua sanitizer chặn 100% secret và raw internal prompt; UI React hiện tại build/lint không lỗi.
5. `src/rag/bootstrap.py` chạy idempotent trên `tmp_path` (và sẵn sàng cho production opt-in), bảo vệ `brand_knowledge = 43` và `good_reports = None`.
6. Toàn bộ test Dual-Flag (`rag_v2_enabled=False` và `True`), `154+` pytest hiện có, `compileall`, và frontend `eslint` + `vite build` đều **PASS 100%**.
