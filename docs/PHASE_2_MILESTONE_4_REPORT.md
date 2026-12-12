# Phase 2 — Milestone 4: Implementation & Verification Report
## RAG Evaluation, Retrieval Benchmark & Evidence-Driven Optimization

**Ngày báo cáo:** 2026-12-03  
**Trạng thái:** Hoàn tất triển khai & kiểm thử — Sẵn sàng nghiệm thu / Closure Audit Milestone 4  
**Định vị sản phẩm:** General Marketing Intelligence Platform  

---

## 1. Tóm tắt Điều hành (Executive Summary)

Milestone 4 đã triển khai hoàn chỉnh hạ tầng đánh giá RAG v2 hoàn toàn **offline, tất định, và cô lập tuyệt đối bằng `tmp_path` (`TemporaryDirectory`)**:
- Xây dựng corpus đánh giá cô lập (`benchmarks/rag/corpus/`) gồm **15** mục YAML bổ sung (nâng tổng cộng trong môi trường đánh giá lên **42** `KnowledgeItem`), **10** tệp prose/mâu thuẫn/vòng đời mới, và `manifest.json` gồm **19** nguồn (`15 PUBLISHED`, `1 DEPRECATED`, `1 ARCHIVED`, `1 SOFT_DELETED`, `1 QUARANTINED`).
- Biên soạn độc lập và đóng băng `benchmarks/rag/dataset.json` (**74 câu hỏi** song ngữ `35 VI / 39 EN`, phủ đủ 6 nhóm theo đúng định mức, đầy đủ 8 trường bắt buộc + `relevance_grades` + `probe_claims`, `VALIDATION_ERRORS: 0`) **trước** khi chạy Baseline v0.
- Triển khai [src/rag/evaluation.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/evaluation.py) hỗ trợ **Dual-Track Evaluation** (Track A: `HybridKnowledgeRetriever` thuần; Track B: `SpecializedKnowledgeRouter` + `KnowledgeRAGService` đầu-cuối) so sánh `Dense-only`, `BM25-only`, và `Hybrid RRF`.
- Chạy **Baseline v0** (`benchmarks/rag/results/baseline_v0.json`) và từ bằng chứng cụm lỗi thực tế đã thực hiện tối ưu **zero-dependency** (không sửa `dense_weight`/RRF, không cài package mới, không sửa `dataset.json`), sau đó đo lại **Post-Opt v1** (`benchmarks/rag/results/post_opt_v1.json`), cải thiện mạnh Track B: `Recall@5` từ `0.4970` $\rightarrow$ **`0.7798`**, `MRR` từ `0.4985` $\rightarrow$ **`0.7530`**, `NDCG@5` từ `0.4470` $\rightarrow$ **`0.7102`**, `Abstention F1` từ `0.4000` $\rightarrow$ **`0.6667`**, và giảm `P50 Latency` BM25 từ `21.85 ms` $\rightarrow$ **`9.92 ms`**.
- Toàn bộ **154/154 pytest**, `compileall`, frontend `eslint` + `vite build`, và kiểm tra toàn vẹn dữ liệu production đều **PASS**.

---

## 2. Danh sách File Tạo mới & Chỉnh sửa

### 2.1. File Tạo mới
- [PHASE_2_MILESTONE_4_DESIGN_AND_PLAN.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_2_MILESTONE_4_DESIGN_AND_PLAN.md) — Tài liệu thiết kế kỹ thuật & kế hoạch triển khai M4 đã phê duyệt.
- `benchmarks/rag/corpus/` — Corpus đánh giá cô lập (`manifest.json`, `knowledge_yaml/*.yaml`, `prose/*.txt`).
- [dataset.json](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/benchmarks/rag/dataset.json) — Bộ 74 câu hỏi benchmark song ngữ VI/EN (đóng băng `1.0.0`).
- [evaluation.py](file:///d:/01_Projects_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/evaluation.py) — Metric engine thuần túy, `validate_dataset`, `assert_isolated_paths`, `resolve_embedding_function(..., offline_only=True)`, `RAGEvaluationRunner`, CLI & báo cáo JSON/Markdown.
- [baseline_v0.json](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/benchmarks/rag/results/baseline_v0.json) & [post_opt_v1.json](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/benchmarks/rag/results/post_opt_v1.json) — Kết quả benchmark thô trước và sau tối ưu.
- [PHASE_2_MILESTONE_4_BASELINE_REPORT.md](file:///d:/01_Projects_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_2_MILESTONE_4_BASELINE_REPORT.md) — Báo cáo Baseline v0, phân tích cụm lỗi & so sánh Post-Opt v1.
- [test_rag_evaluation_metrics.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/tests/test_rag_evaluation_metrics.py) — Unit test tính tay các hàm metric + kiểm định tính toàn vẹn `dataset.json`.
- [test_rag_evaluation_runner.py](file:///d:/01_Projects_And_RAG_Projects/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/tests/test_rag_evaluation_runner.py) — Integration test cô lập `tmp_path`, kiểm tra tất định, bảo vệ production, và offline embedding guard.
- [PHASE_2_MILESTONE_4_REPORT.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_2_MILESTONE_4_REPORT.md) — Báo cáo nghiệm thu tổng hợp M4 này.

### 2.2. File Chỉnh sửa (Tối thiểu, Zero-Dependency, Backward-Compatible)
- [service.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/service.py) — Thêm tham số tùy chọn `retrieval_config`, phương thức `query_grounded_with_trace()`, và cache `BM25OkapiIndex` theo `(mtime_ns, st_size)` + tái sử dụng `DenseChromaRetriever`.
- [domain_router.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/domain_router.py) — Sửa ranh giới từ (`\btính\b`), thứ tự ưu tiên `classify_intent()`, khớp `short_id` trong `_exact_registry_matches()`, và mở rộng prose fallback sang `[BEST_PRACTICE, CASE_STUDY, PRINCIPLE]`.
- [abstention.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/abstention.py) — Miễn trừ câu hỏi định nghĩa/công thức khỏi `UNSUPPORTED_BY_DATA` khi không yêu cầu tính toán cột thiếu; siết điều kiện `_detect_conflicts()` tránh báo nhầm trên prose thông thường.
- [IMPLEMENTATION_ROADMAP.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/IMPLEMENTATION_ROADMAP.md) & [CHANGELOG.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/CHANGELOG.md) — Cập nhật tiến độ M4.

---

## 3. Kết quả Kiểm thử & Xác minh (Verification Gates)

| Hạng mục kiểm tra | Lệnh thực thi | Kết quả | Trạng thái |
|---|---|---|---|
| Dataset Validation | `.\venv\Scripts\python.exe -c "...validate_dataset(ds)"` | `VALIDATION_ERRORS: 0` (74 items, 6 quotas) | **PASS** |
| Baseline v0 Benchmark | `.\venv\Scripts\python.exe -m src.rag.evaluation --embedding-backend hash` | Exit `0`, xuất `baseline_v0.json` | **PASS** |
| Post-Opt v1 Benchmark | `RAGEvaluationRunner.run()` trên `dataset.json` đóng băng | Exit `0`, xuất `post_opt_v1.json` | **PASS** |
| Python Compile Check | `.\venv\Scripts\python.exe -m compileall -q src tests` | `COMPILEALL_EXIT=0` | **PASS** |
| Full Pytest Suite | `.\venv\Scripts\python.exe -m pytest -q` | **`154 passed`** in `86.23s` (145 cũ + 9 mới, 0 failed, 0 skipped) | **PASS** |
| Frontend ESLint & Build | `Push-Location frontend; npm run lint; npm run build` | `LINT=0 BUILD=0` (built in `4.25s`) | **PASS** |
| Production Data Integrity | Python check trên `DATA_DIR` & `pipeline_settings` | `rag_v2_enabled: False`, `brand_knowledge: 43`, `good_reports: None`, `lifecycle_db_exists: False`, `memory_db_exists: True` | **PASS** |
| Semantic Embedding Offline Run | `embedding_backend="sentence_transformer"` (`offline_only=True`) | Không chạy được do thiếu cache weight cục bộ hoàn chỉnh (được kiểm tra bởi offline guard test) | **BLOCKED (Expected Offline Guard)** |

*Lưu ý: Không có test nào bị `FAIL` hay `SKIPPED`.*

---

## 4. Hạn chế Đã biết (Known Limitations)

1. **`SimpleHashEmbeddingFunction` vs Semantic Embeddings:** Do môi trường chạy offline tuyệt đối và cache cục bộ của `all-MiniLM-L6-v2` trên máy chưa đầy đủ, toàn bộ số đo được chạy với `embedding_backend="hash"`. Khi máy có sẵn cache semantic model, có thể chạy lại ngay qua `--embedding-backend sentence_transformer`.
2. **Unanswerable Entity-Absent Queries khi `claims=None`:** Với câu hỏi về thực thể không tồn tại/đã xóa (`TET2024FIX`, `Q4 2027`), nếu gọi `query_grounded()` mà không truyền `claims`, dịch vụ mặc định tạo claim từ chính các hit liên quan thấp nên chưa có lớp Query-to-Evidence Relevance Gate để tự từ chối. Nội dung này được giữ làm backlog cho Phase 3.

---

## 5. Trạng thái Toàn vẹn Dữ liệu Production

- `rag_v2_enabled`: **`False`**
- `data/chromadb/` (`brand_knowledge`): **`43` documents** (nguyên vẹn)
- `data/chromadb/` (`good_reports`): **`None`**
- `data/knowledge_lifecycle.db`: **`False`** (không tồn tại trên production)
- `data/memory.db`: **`True`** (tồn tại, không bị chỉnh sửa)
- Không cài đặt thêm bất kỳ package nào trong `venv\`.
