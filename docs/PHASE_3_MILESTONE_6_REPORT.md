# Phase 3 — Milestone 6: Implementation & Verification Report
## RAG v2 Production Integration & End-to-End Agent Pipeline

**Ngày báo cáo:** 2026-12-03  
**Trạng thái:** Hoàn tất triển khai & kiểm thử Dual-Flag — Chờ nghiệm thu trước khi mở giao diện Web (Milestone 7)  
**Định vị sản phẩm:** General Marketing Intelligence Platform  

---

## 1. Tóm tắt Điều hành (Executive Summary)

Milestone 6 đã tích hợp hoàn chỉnh hệ thống RAG v2 vào `CorePipelineService`, `MarketingRouterAgent`, `ToolRegistry`, 6+1 Agents, `ReportExportTool`, và REST/SSE (`app.py`) theo đúng thiết kế đã duyệt tại [PHASE_3_MILESTONE_6_INTEGRATION_DESIGN.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_3_MILESTONE_6_INTEGRATION_DESIGN.md):
- **Điểm điều phối tập trung:** [RetrievalGateway](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/runtime_adapter.py) là nơi duy nhất phân giải cờ `rag_v2_enabled` (`override -> env RAG_V2_ENABLED -> settings -> False`), khởi tạo lười `KnowledgeRAGService` chỉ khi `rag_v2_enabled=True` nên khi tắt cờ tuyệt đối không tạo `data/knowledge_lifecycle.db`.
- **Không ghi đè SQL/Metrics trên luồng `hybrid`:** Khi câu hỏi thuộc `hybrid` (có dữ liệu SQLite/`MetricsTool` hợp lệ) mà nhánh RAG v2 thiếu tri thức (`INSUFFICIENT_EVIDENCE` / `QUERY_ENTITY_ABSENT_IN_EVIDENCE`), hệ thống gắn `hybrid_sql_preserved=True` và bảo toàn toàn bộ phân tích định lượng; chỉ các câu hỏi thuần tri thức (`vector`-only) thiếu bằng chứng mới chặn trả lời (`can_answer=False`).
- **Entity-Absent & Temporal Relevance Gate:** Giải quyết triệt để hạn chế đã ghi nhận ở M4 (`TET2024FIX`, `VOUCHER2023LEGACY`, `Q4 2027`, `Galaxy S28`), nâng `Abstention F1` trên bộ 74 câu đóng băng từ `0.6667` $\rightarrow$ **`0.8108`** mà **giữ nguyên `False Abstention Rate = 0.0714`**.
- **An toàn Production & Tương thích ngược:** Toàn bộ **`164/164 pytest`**, `compileall`, frontend `eslint` + `vite build`, và kiểm tra toàn vẹn dữ liệu production đều **PASS** (`rag_v2_enabled=False`, `brand_knowledge=43`, `good_reports=None`).

---

## 2. Danh sách File Tạo mới & Chỉnh sửa

### 2.1. File Tạo mới
- [runtime_adapter.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/runtime_adapter.py) — `RetrievalGateway`, `UnifiedRetrievalBundle`, `resolve_rag_v2_enabled()`, `preferred_tool_name()`, bounded failure handling.
- [context_budget.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/context_budget.py) — `ContextBudgetManager`, `AGENT_KNOWLEDGE_SCOPES` cho 6+1 agent, `estimate_tokens()`, bảo toàn `[CIT:<citation_id> | source:<source_id> | status:<verification_status>]`.
- [bootstrap.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/bootstrap.py) — CLI opt-in idempotent (`--source-dir`, `--output-dir`, `--dry-run`) bảo vệ `brand_knowledge` & `good_reports`.
- [test_rag_runtime_adapter.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/tests/unit/test_rag_runtime_adapter.py) — Unit test `RetrievalGateway`, `knowledge_search`, lazy-init & bounded degradation.
- [test_context_budget_and_entity_gate.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/tests/unit/test_context_budget_and_entity_gate.py) — Unit test `ContextBudgetManager`, Entity-Absent Gate, và SSE sanitizer.
- [test_pipeline_rag_v2_dual_flag_e2e.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/tests/integration/test_pipeline_rag_v2_dual_flag_e2e.py) — Integration & E2E Mock Mode trên cả `rag_v2_enabled=False` và `rag_v2_enabled=True` (`tmp_path`).

### 2.2. File Chỉnh sửa
- [abstention.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/abstention.py) — Bổ sung `_check_query_entity_relevance()` (Entity-Absent & Temporal Relevance Gate).
- [tool_registry.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/tool_registry.py) — Nối `vector_search` qua `RetrievalGateway`, đăng ký tool `knowledge_search`, mở rộng `ExportReportInput`.
- [router_agent.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/router_agent.py) — Tích hợp `RetrievalGateway` + `retrieval_bundle` (không rải `if rag_v2_enabled:`).
- [schemas_agents.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/schemas_agents.py) & [agents.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/agents.py) — Thêm `citation_ids` và `abstention_status` (additive).
- [pipeline.py](file:///d:/01_Projects_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/pipeline.py) — Điều phối lát cắt evidence theo từng agent, Hybrid SQL/Metrics Preservation, Post-Generation Structured Claim Verification, lan truyền `citations`/`abstention`/`retrieval_trace`.
- [schemas.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/schemas.py), [dashboard_builder.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/utils/dashboard_builder.py), [reporting.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/core/reporting.py) — Trường additive `citations`, `abstention`, `retrieval_trace` (ẩn khỏi `DashboardData.model_dump()` khi chưa kích hoạt RAG v2 để giữ nguyên 100% hợp đồng cũ), và mục phụ `## Verified Evidence & Citations` ở cuối Report.
- [app.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/app.py) — Bổ sung `"retrieval"` vào `/api/health` và `_sanitize_sse_payload()` trước `_sse_frame()`.

---

## 3. Bằng chứng Kiểm chứng Dual-Flag & Bộ 74 câu M4

### 3.1. Tác động của Entity-Absent & Temporal Relevance Gate trên Bộ 74 câu Đóng băng M4 (`embedding_backend="hash"`, Track B Hybrid)

| Chỉ số | M4 Post-Opt v1 (Trước Gate) | M6 (Sau Entity-Absent Gate) | Delta |
|---|---:|---:|---:|
| `Abstention Precision` | 0.7333 | **0.7895** | **+0.0562** |
| `Abstention Recall` | 0.6111 | **0.8333** | **+0.2222** |
| `Abstention F1` | 0.6667 | **0.8108** | **+0.1441** |
| `False Abstention Rate` | 0.0714 | **0.0714** | **0.0000 (Không tăng)** |
| `Unsafe Answer Rate` | 0.3889 | **0.1667** | **-0.2222** |

### 3.2. Bằng chứng Tích hợp Dual-Flag E2E (`test_pipeline_rag_v2_dual_flag_e2e.py`)
- **`rag_v2_enabled = False`:** Chạy E2E Mock Mode qua `BrandKnowledgeDB`, không tạo `knowledge_lifecycle.db`, `citations == []`, `retrieval_trace is None`, toàn bộ test M0 và `DashboardData` contract giữ nguyên 100%.
- **`rag_v2_enabled = True` (trên `tmp_path` bootstrap bằng `src/rag/bootstrap.py`):**
  - Fast-track & 6-agent parallel hoàn tất `COMPLETED`, lan truyền `citations`, `abstention`, `retrieval_trace` sang `DashboardData`, Markdown Report (`## Verified Evidence & Citations`), và SSE `/api/stream/pipeline-status`.
  - Luồng `hybrid` có SQL hợp lệ + mã `TET2024FIX` vắng mặt trong RAG bảo toàn phân tích SQL (`hybrid_sql_preserved=True`).
  - Luồng thuần `vector` với mã `TET2024FIX` tự động từ chối (`can_answer=False`, không bịa đặt).

---

## 4. Kết quả Toàn bộ Verification Gates

| Hạng mục kiểm tra | Lệnh thực thi | Kết quả | Trạng thái |
|---|---|---|---|
| Bootstrap Dry-Run | `.\venv\Scripts\python.exe -m src.rag.bootstrap --dry-run` | Phát hiện 9 files, `brand_knowledge: 43`, `good_reports: null`, 0 ghi | **PASS** |
| M4 74-Query Gate Check | `RAGEvaluationRunner.run(modes=('hybrid',))` (`hash`) | `Abstention F1 = 0.8108`, `FalseAbst = 0.0714` | **PASS** |
| Python Compile Check | `.\venv\Scripts\python.exe -m compileall -q app.py main.py src tests` | `COMPILEALL_EXIT=0` | **PASS** |
| Full Pytest Suite | `.\venv\Scripts\python.exe -m pytest -q` | **`164 passed`** in `97.12s` (154 cũ + 10 mới M6, 0 failed, 0 skipped) | **PASS** |
| Frontend ESLint & Build | `Push-Location frontend; npm run lint; npm run build` | `LINT=0 BUILD=0` (built in `2.60s`) | **PASS** |
| Production Data Integrity | Python check trên `DATA_DIR`, `pipeline_settings`, `.env` | `rag_v2_enabled: False`, `brand_knowledge: 43`, `good_reports: None`, `lifecycle_db_exists: False`, `memory_db_exists: True`, `env_exists: True` | **PASS** |
| Live LLM / Semantic HF Weights | — | Không chạy theo ràng buộc offline & Mock Mode | **SKIPPED (Policy)** |

---

## 5. Trạng thái Toàn vẹn Dữ liệu & Hạn chế Đã biết

- **Production Data:** `rag_v2_enabled = False`, `brand_knowledge = 43`, `good_reports = None`, `data/knowledge_lifecycle.db` chưa tồn tại, `data/memory.db` & `.env` nguyên vẹn, không cài thêm package mới.
- **Known Limitations:** Giao diện React hiện tại chưa có panel hiển thị `citations`, `abstention`, và `retrieval_trace` (thuộc phạm vi Milestone 7 tiếp theo); Production `marketing_knowledge_v2` chưa được bootstrap tự động (chỉ chạy qua CLI `python -m src.rag.bootstrap` khi sẵn sàng bật cờ).
