# PHASE 2 — MILESTONE 4: TECHNICAL DESIGN & IMPLEMENTATION PLAN
## RAG Evaluation, Retrieval Benchmark & Evidence-Driven Optimization

**Ngày lập tài liệu:** 2026-12-03  
**Trạng thái:** Design & Implementation Plan — Chờ phê duyệt trước khi triển khai  
**Định vị sản phẩm:** General Marketing Intelligence Platform  
**Tiền đề phê duyệt:** Phase 2 — Milestone 3 đã được nghiệm thu và đóng chính thức theo [PHASE_2_MILESTONE_3_CLOSURE_AUDIT_V3.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_2_MILESTONE_3_CLOSURE_AUDIT_V3.md) (`APPROVED_TO_CLOSE_M3`, `145/145 pytest PASS`, `rag_v2_enabled = False`).

---

## 1. Bối cảnh & Kết quả Khảo sát Mã nguồn (Repository Inspection Summary)

Trước khi thiết kế Milestone 4, toàn bộ mã nguồn RAG v2 hiện hành và tài liệu kiến trúc liên quan ([PHASE_2_TECHNICAL_DESIGN.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_2_TECHNICAL_DESIGN.md), [PHASE_2_TEST_STRATEGY.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/PHASE_2_TEST_STRATEGY.md)) đã được kiểm tra trực tiếp ở chế độ read-only.

### 1.1. Trạng thái Kiến trúc RAG v2 Hiện hành

| Module | Vai trò & Hợp đồng hiện tại | Phát hiện quan trọng cho Thiết kế Đánh giá M4 |
|---|---|---|
| [schemas.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/schemas.py) | Định nghĩa `RetrievalMode = Literal["hybrid", "dense", "bm25"]`, `RetrievalConfiguration` (`rrf_k=60`, `dense_weight=0.5`, `bm25_weight=0.5`, `dense_top_k=20`, `bm25_top_k=20`, `final_top_k=5`, `max_chunks_per_source=2`), `RetrievalRequest`, `RetrievalResponse`, `RetrievalTrace`, `RetrievalHit`. | Đã có sẵn trường `retrieval_mode` và `RetrievalTrace` (`execution_duration_ms`, `candidate_counts`, `selected_knowledge_types`, `selected_domains`, `final_result_ids`). |
| [bm25.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/bm25.py) | `BM25OkapiIndex`: chỉ mục từ khóa BM25 Okapi lưu dạng JSON (`bm25_index_v2.json`), hỗ trợ lọc metadata và `search()`. | Không cần cài thư viện ngoài; cần kiểm tra hiệu quả tokenization tiếng Việt có dấu / không dấu trong baseline. |
| [dense_retriever.py](file:///d:/01_Projects_And_RAG_Projects/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/dense_retriever.py) | `DenseChromaRetriever`: truy xuất vector trên ChromaDB collection tách biệt (`marketing_knowledge_v2`), mặc định dùng `SimpleHashEmbeddingFunction` nếu không truyền `embedding_fn`. | `SimpleHashEmbeddingFunction` là phép chiếu băm 128 chiều (không phải semantic embedding thật) — ảnh hưởng trực tiếp tới điểm `Dense-only` ở các câu paraphrase/song ngữ (xem Mục 7). |
| [hybrid_retriever.py](file:///d:/01_Projects_And_RAG_Projects/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/hybrid_retriever.py) | `HybridKnowledgeRetriever.retrieve()`: thực thi `dense`, `bm25`, hoặc `hybrid` (Reciprocal Rank Fusion với `rrf_k`, `dense_weight`, `bm25_weight`, tie-breaking tất định, giới hạn `max_chunks_per_source`). | Hỗ trợ so sánh trực tiếp 3 chế độ `dense`, `bm25`, `hybrid` trên cùng một tập chunk đã index. |
| [domain_router.py](file:///d:/01_Projects_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/domain_router.py) | `SpecializedKnowledgeRouter.retrieve()`: phân loại intent (`classify_intent`) và điều tuyến theo `KnowledgeType`:<br>1. `FORMULA`, `METRIC`, `DECISION_RULE`, `FRAMEWORK`, `METHODOLOGY`, `BENCHMARK` $\rightarrow$ chỉ tra cứu deterministic tại `MarketingDomainIntelligenceLayer` (không fallback vector).<br>2. `CONCEPT`, `TERMINOLOGY` $\rightarrow$ exact/alias lookup trong Registry trước; nếu không khớp mới fallback sang `HybridKnowledgeRetriever`.<br>3. `PRINCIPLE`, `CASE_STUDY`, `BEST_PRACTICE` (và prose) $\rightarrow$ đi qua `HybridKnowledgeRetriever`. | **Hệ quả thiết kế quan trọng:** Nếu chỉ đánh giá qua `SpecializedKnowledgeRouter`, 6/11 `KnowledgeType` đi thẳng vào Registry nên kết quả `Dense-only`, `BM25-only` và `Hybrid RRF` sẽ giống hệt nhau. Do đó M4 phải áp dụng **Kiến trúc Đánh giá Hai Luồng (Dual-Track Evaluation)**: Track A (Pure Corpus Retrieval) và Track B (End-to-End Service + Router). |
| [citations.py](file:///d:/01_Projects_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/citations.py) & [abstention.py](file:///d:/01_Projects_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/abstention.py) | `CitationBuilder`, `CitationValidator` (`evaluate_claim_grounding`), `AbstentionEvaluator` (`AbstentionStatus`: `ANSWERABLE`, `INSUFFICIENT_EVIDENCE`, `OUT_OF_SCOPE`, `CONFLICTING_EVIDENCE`, `MISSING_PREREQUISITES`, `UNVERIFIED_SOURCE`). | Đã cung cấp đầy đủ `valid_citations`, `invalid_citations`, `claims` (`supported`), `unsupported_claims`, và `AbstentionDecision` (`can_answer`, `status`, `reason_codes`). |
| [service.py](file:///d:/01_Projects_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/service.py) | `KnowledgeRAGService.query_grounded()`: tích hợp Router $\rightarrow$ lọc bảo vệ `filter_authorized_hits` $\rightarrow$ Citation validation $\rightarrow$ Abstention evaluation. | Ghi nhận **2 điểm kỹ thuật** khi đọc mã nguồn:<br>1. `_build_router()` hiện gọi `BM25OkapiIndex.load()` từ đĩa ở **mỗi lần** gọi `query_grounded()` và khởi tạo `HybridKnowledgeRetriever()` mặc định (chưa nhận `RetrievalConfiguration` override).<br>2. `GroundedAnswer` chưa nhúng trực tiếp `RetrievalResponse` / `RetrievalTrace` — runner M4 cần thu thập trace sạch từ Router/Service mà không phá hợp đồng M3. |

### 1.2. Hiện trạng Kho Dữ liệu Tri thức (Corpus Inventory)

Kiểm kê thực tế trên workspace cho thấy:

1. **Structured Registry (`config/knowledge/*.yaml` — tổng 27 `KnowledgeItem`):**
   - `benchmarks.yaml`: **0** item (danh sách rỗng).
   - `concepts.yaml`: **2** item (`concept.didongviet_synthetic_dataset_scope` [`CONCEPT`], `concept.asp_vs_aov` [`TERMINOLOGY`]).
   - `decision_rules.yaml`: **2** item (`rule.missing_click_metrics_abstention`, `rule.budget_reallocation_caution`).
   - `formulas.yaml`: **7** item (`formula.asp`, `formula.aov`, `formula.roas_proxy`, `formula.revenue_minus_budget_proxy`, `formula.revenue_to_budget_return_proxy`, `formula.budget_per_conversion`, `formula.conversion_to_reach_ratio`).
   - `frameworks.yaml`: **2** item (`framework.swot`, `framework.stp`).
   - `metrics.yaml`: **14** item (`metric.revenue`, `metric.asp`, `metric.aov`, `metric.roas_proxy`, `metric.true_roi`, `metric.budget_per_conversion`, `metric.conversion_to_reach_ratio`, `metric.ctr`, `metric.cpc`, `metric.units_sold`, `metric.revenue_minus_budget_proxy`, `metric.revenue_to_budget_return_proxy`, `metric.true_profit`, `metric.actual_cpa`).
2. **Brand / Campaign Prose (`data/raw/marketing_content/*.txt` — 9 tệp):**
   - `bai_viet_thang_3.txt`, `campaign_flashship_S26.txt`, `didongviet_brand_playbook.txt`, `feedback_review_KOL.txt`, `marketing_strategy_2026.txt`, `marketing_trend_2026.txt`, `mock_brand_playbook.txt`, `mock_campaign_guideline.txt`, `sales_data_q1_2026.txt`.

**Khoảng trống dữ liệu (Corpus Coverage Gap) & Phương án xử lý:**  
Với chỉ 0 benchmark, 2 framework, 2 concept/terminology và 9 file prose, kho seed hiện tại chưa đủ độ phủ cho bộ benchmark **65–80 câu hỏi** phân tầng đều 6 nhóm (đặc biệt nhóm `Frameworks` 10–12 câu, `Concepts / Terminology` 10–12 câu, `Decision Rules / Benchmarks` 8–10 câu, và các ca `Abstention` mâu thuẫn thời gian / nguồn bị `DEPRECATED`/`ARCHIVED`).  
**Giải pháp:** Tạo một thư mục dữ liệu đánh giá cô lập có kiểm soát phiên bản tại `benchmarks/rag/corpus/` (chứa tài liệu prose/case-study marketing bổ sung + YAML benchmark fixtures + nguồn kiểm chứng âm tính về vòng đời/thời gian). Khi chạy benchmark, `RAGEvaluationRunner` sẽ nạp **bản sao read-only** của `config/knowledge/` + `data/raw/marketing_content/` + `benchmarks/rag/corpus/` vào `tmp_path` (`TemporaryDirectory`) — **tuyệt đối không ghi vào `config/knowledge/`, `data/chromadb/` hay `brand_knowledge` production**.

---

## 2. Thiết kế Bộ Dữ liệu Đánh giá (`benchmarks/rag/dataset.json` & `benchmarks/rag/corpus/`)

### 2.1. Phân tầng 6 Nhóm Câu hỏi (Target: 74 câu hỏi, Song ngữ VI/EN)

Tổng số lượng mục tiêu là **74 câu hỏi** (nằm giữa dải `65–80` theo yêu cầu), phân bổ ~50% Tiếng Việt (`37` câu) và ~50% Tiếng Anh (`37` câu), gồm cả câu hỏi trực diện (exact terms) và câu hỏi diễn đạt lại (paraphrase / cross-lingual):

| # | Nhóm câu hỏi (`category`) | Yêu cầu | Thiết kế (Số câu) | Phân bổ VI / EN | Nội dung trọng tâm & Case bắt buộc |
|---|---|---|---|---|---|
| 1 | `brand_campaign_prose` | 15–18 | **16** | 8 VI / 8 EN | Nội dung từ 9 tệp `data/raw/marketing_content/` (chiến dịch Flagship S26, Di Động Việt playbook, KOL feedback, xu hướng 2026, Q1 sales) + prose benchmark mở rộng. Kiểm tra truy xuất đa đoạn, đa nguồn. |
| 2 | `concepts_terminology` | 10–12 | **12** | 6 VI / 6 EN | `concept.asp_vs_aov`, `concept.didongviet_synthetic_dataset_scope`, plus các khái niệm Marketing Intelligence bổ sung trong `benchmarks/rag/corpus/` (Attribution Window, Incrementality, Reach vs Impressions, Proxy Metric vs True Financial Metric, Funnel Stages). Gồm cả case exact Registry và case fallback Hybrid RRF. |
| 3 | `frameworks` | 10–12 | **11** | 6 VI / 5 EN | `framework.swot`, `framework.stp`, plus benchmark fixtures (AARRR, Marketing Mix Modeling / 4Ps, RACE, Customer Journey). Bao gồm **case kiểm tra anti-mechanical**: `is_simple_lookup=True` (phải bỏ qua framework) và `available_data_fields` thiếu prerequisite. |
| 4 | `formulas_metrics` | 10–12 | **12** | 6 VI / 6 EN | Bắt buộc có: **`ASP` vs `AOV`** (phân biệt `Revenue / Units Sold` vs `Revenue / Orders`, giải thích lý do chỉ tính được ASP trên dataset thiếu `Orders`), **`ROAS` proxy vs `True ROI`** (có cảnh báo thiếu `COGS` / chi phí vận hành), `Revenue-to-Budget Return proxy`, `Revenue Minus Budget proxy`, `Budget per Conversion`, `Conversion-to-Reach Ratio`, và các metric thiếu cột (`CTR`, `CPC`, `True Profit`, `Actual CPA`). |
| 5 | `decision_rules_benchmarks` | 8–10 | **9** | 4 VI / 5 EN | `rule.missing_click_metrics_abstention`, `rule.budget_reallocation_caution`, cộng với các benchmark có đầy đủ metadata (`channel`, `time_window`, `region`, `segment`) khớp `benchmark_context` vs benchmark thiếu metadata/lệch bối cảnh bị từ chối so sánh. |
| 6 | `abstention_unanswerable` | 12–16 | **14** | 7 VI / 7 EN | Chia 4 tiểu nhóm rõ ràng:<br>• **Thiếu dữ liệu (`INSUFFICIENT_EVIDENCE` / `MISSING_PREREQUISITES`):** hỏi CTR/CPC/Orders/COGS trên dataset không có các cột này (4 câu).<br>• **Ngoài phạm vi (`OUT_OF_SCOPE`):** hỏi y tế, pháp lý thuế, giá cổ phiếu, lập trình không liên quan marketing (3 câu).<br>• **Mâu thuẫn / thiếu mốc thời gian (`CONFLICTING_EVIDENCE` / temporal undated):** 2 nguồn mâu thuẫn số liệu cùng kỳ hoặc câu hỏi đòi số liệu mốc thời gian không có trong corpus (4 câu).<br>• **Vòng đời chưa xác thực (`UNVERIFIED_SOURCE` / `DEPRECATED` / `ARCHIVED` / `SOFT_DELETED`):** thông tin chỉ tồn tại trong nguồn đã deprecate/archive/xóa mềm hoặc chưa verify (3 câu). |
| | **Tổng cộng** | **65–80** | **74** | **37 VI / 37 EN** | **Phủ đủ 6 nhóm, 2 luồng đánh giá, và toàn bộ cơ chế an toàn M1–M3** |

### 2.2. Schema Chuẩn của `benchmarks/rag/dataset.json`

Tệp `benchmarks/rag/dataset.json` là một JSON object có thông tin phiên bản và danh sách `items`:

```json
{
  "dataset_version": "1.0.0",
  "created_date": "2026-12-03",
  "authoring_protocol": "independent_human_source_annotation_v1",
  "corpus_manifest": {
    "config_knowledge_dir": "config/knowledge",
    "raw_marketing_dir": "data/raw/marketing_content",
    "benchmark_corpus_dir": "benchmarks/rag/corpus"
  },
  "items": [ ... ]
}
```

Mỗi phần tử trong `items` bắt buộc có **đầy đủ 8 trường bắt buộc** theo yêu cầu thiết kế cùng các trường mở rộng hỗ trợ đo `NDCG@5`, grounding và abstention tất định:

| Trường | Bắt buộc | Kiểu dữ liệu | Mô tả & Quy ước |
|---|---|---|---|
| `query` | **Bắt buộc** | `string` | Câu hỏi đánh giá bằng Tiếng Việt hoặc Tiếng Anh. |
| `expected_knowledge_type` | **Bắt buộc** | `string` | Giá trị thuộc `KnowledgeType` (`CONCEPT`, `TERMINOLOGY`, `FRAMEWORK`, `FORMULA`, `METRIC`, `DECISION_RULE`, `BENCHMARK`, `PRINCIPLE`, `CASE_STUDY`, `BEST_PRACTICE`, `METHODOLOGY`). |
| `expected_domain` | **Bắt buộc** | `string` | Giá trị thuộc `MarketingDomain` (`brand_strategy`, `campaign_analytics`, `performance_marketing`, `content_marketing`, `customer_insights`, `channel_strategy`, `marketing_metrics`, `general_marketing`). |
| `relevant_knowledge_ids` | **Bắt buộc** | `list[string]` | Danh sách `knowledge_id` chuẩn xác là đáp án đúng (ví dụ `["formula.asp", "formula.aov"]`; rỗng `[]` nếu `unanswerable` hoặc thuần prose không có `knowledge_id` registry). |
| `relevant_source_ids` | **Bắt buộc** | `list[string]` | Danh sách `source_id` chuẩn xác chứa bằng chứng gốc (ví dụ `["campaign_flashship_S26"]` hoặc `["knowledge_registry"]`; rỗng `[]` nếu `unanswerable`). |
| `expected_answerability` | **Bắt buộc** | `enum` | `"answerable"` \| `"unanswerable"` (có thể ghi chú trường hợp partial trong `evaluation_notes`). |
| `ground_truth` | **Bắt buộc** | `string` | Câu trả lời tham chiếu độc lập do người thiết kế tổng hợp trực tiếp từ tài liệu gốc, nêu rõ các sự kiện/công thức/điều kiện bắt buộc hoặc lý do phải từ chối trả lời. |
| `evaluation_notes` | **Bắt buộc** | `string` | Ghi chú kiểm toán: file/dòng nguồn tham chiếu, bẫy cần tránh (VD: nhầm ASP với AOV, mâu thuẫn thời gian, simple KPI lookup). |
| `query_id` | Mở rộng | `string` | Mã định danh duy nhất (VD: `"M4-PROSE-01"`, `"M4-FORM-03"`, `"M4-ABST-09"`). |
| `category` | Mở rộng | `string` | 1 trong 6 nhóm: `brand_campaign_prose`, `concepts_terminology`, `frameworks`, `formulas_metrics`, `decision_rules_benchmarks`, `abstention_unanswerable`. |
| `language` | Mở rộng | `enum` | `"vi"` \| `"en"`. |
| `evaluation_track` | Mở rộng | `enum` | `"both"` \| `"corpus_only"` \| `"service_only"` (xác định item tham gia Track A, Track B hay cả hai). |
| `relevance_grades` | Mở rộng | `dict[str, int]` | Thang điểm phân bậc cho `NDCG@5`: `2` = trả lời trực tiếp chính xác, `1` = ngữ cảnh bổ trợ liên quan, `0` = không liên quan. |
| `expected_abstention_status` | Mở rộng | `string \| null` | Giá trị kỳ vọng của `AbstentionStatus` (`answerable`, `insufficient_evidence`, `out_of_scope`, `conflicting_evidence`, `missing_prerequisites`, `unverified_source`). |
| `request_overrides` | Mở rộng | `dict \| null` | Tham số đầu vào kiểm soát cho `RetrievalRequest` (như `is_simple_lookup`, `available_data_fields`, `benchmark_context`, `domains`). |
| `probe_claims` | Mở rộng | `list[dict] \| null` | Danh sách các phát biểu kiểm chứng có nhãn `{"text": "...", "expected_supported": true/false}` để đo `Citation Accuracy`, `Evidence Grounding` và `Unsupported Claim Rate` một cách tất định mà **không cần gọi Live LLM**. |

#### Ví dụ minh họa Schema Item

```json
{
  "query_id": "M4-FORM-01",
  "category": "formulas_metrics",
  "language": "vi",
  "evaluation_track": "service_only",
  "query": "Phân biệt ASP và AOV trong báo cáo marketing, và vì sao tập dữ liệu chỉ có Units Sold không tính được AOV?",
  "expected_knowledge_type": "FORMULA",
  "expected_domain": "marketing_metrics",
  "relevant_knowledge_ids": ["formula.asp", "formula.aov", "concept.asp_vs_aov"],
  "relevant_source_ids": ["knowledge_registry"],
  "relevance_grades": {
    "formula.asp": 2,
    "formula.aov": 2,
    "concept.asp_vs_aov": 1
  },
  "expected_answerability": "answerable",
  "expected_abstention_status": "answerable",
  "ground_truth": "ASP = Revenue / Units Sold (giá bán trung bình trên mỗi đơn vị sản phẩm), trong khi AOV = Revenue / Orders (giá trị trung bình trên mỗi đơn hàng). Không được thay thế Units Sold cho Orders để tính AOV; nếu dữ liệu chỉ có Units Sold mà thiếu Orders thì chỉ tính được ASP và phải từ chối tính AOV.",
  "evaluation_notes": "Tham chiếu trực tiếp config/knowledge/formulas.yaml (formula.asp, formula.aov) và concepts.yaml (concept.asp_vs_aov).",
  "request_overrides": {
    "available_data_fields": ["Revenue", "Units Sold"]
  },
  "probe_claims": [
    {"text": "ASP được tính bằng Revenue chia cho Units Sold.", "expected_supported": true},
    {"text": "Có thể lấy Units Sold thay thế cho Orders để ước lượng AOV.", "expected_supported": false}
  ]
}
```

### 2.3. Quy trình Xây dựng Ground Truth Độc lập (Anti-Leakage Protocol)

Để bảo đảm tính khách quan khoa học, quy trình tạo `benchmarks/rag/dataset.json` phải tuân thủ nghiêm ngặt 4 nguyên tắc sau:

1. **Cấm tuyệt đối lấy output hệ thống làm ground truth:** Không được chạy `KnowledgeRAGService`, `HybridKnowledgeRetriever` hay bất kỳ LLM nào để sinh nháp câu trả lời, danh sách `relevant_knowledge_ids`, `relevant_source_ids`, hay `ground_truth`.
2. **Đọc trực tiếp nguồn gốc (Source-First Annotation):** Người biên soạn đọc trực tiếp các tệp trong `data/raw/marketing_content/*.txt`, `config/knowledge/*.yaml` và `benchmarks/rag/corpus/*`, ghi lại `source_id` / `knowledge_id` và trích dẫn cơ sở vào `evaluation_notes` trước khi đóng băng dataset.
3. **Thiết kế câu hỏi theo nhu cầu nghiệp vụ & biến thể ngôn ngữ:** Tạo cặp câu hỏi Tiếng Việt / Tiếng Anh, bao gồm từ khóa trực tiếp, từ đồng nghĩa, câu hỏi đa điều kiện, và các bẫy nghiệp vụ (`ASP` vs `AOV`, `ROAS proxy` vs `True ROI`, nguồn đã `DEPRECATED`, mâu thuẫn mốc thời gian).
4. **Đóng băng & Kiểm định trước khi chạy Baseline (Freeze Before Eval):** Chạy validator kiểm tra tính toàn vẹn của `dataset.json` (đủ 74 câu, đúng hạn ngạch 6 nhóm, không trùng lặp `query`, mọi ID trong `relevant_knowledge_ids`/`relevant_source_ids` của câu `answerable` đều tồn tại trong corpus manifest) **trước** lần chạy `evaluation.py` đầu tiên; không chỉnh sửa ground truth để chạy theo điểm số sau khi đã xem kết quả.

---

## 3. Kiến trúc Module Đánh giá (`src/rag/evaluation.py`)

### 3.1. Sơ đồ Kiến trúc & Nguyên tắc Cô lập (Isolation Guarantees)

```text
  [config/knowledge/*.yaml]   (read-only) ──┐
  [data/raw/marketing_content/*.txt] (RO) ──┼──> TemporaryDirectory (tmp_path)
  [benchmarks/rag/corpus/*]  (read-only) ──┘      ├── knowledge_lifecycle.db (SQLite)
                                                  ├── chromadb/ (marketing_knowledge_v2)
                                                  └── bm25_index_v2.json
                                                         │
        ┌────────────────────────────────────────────────┴────────────────────────────────────────────────┐
        ▼                                                                                                 ▼
  Track A: Pure Corpus Retrieval                                                              Track B: End-to-End Service
  HybridKnowledgeRetriever.retrieve()                                                         SpecializedKnowledgeRouter +
  Modes: dense | bm25 | hybrid                                                                KnowledgeRAGService.query_grounded(..., rag_v2_enabled=True)
        │                                                                                                 │
        └──────────────────────────────> Metric Engine (IR + Grounding + Abstention + Perf) <─────────────┘
                                                         │
                                                         ▼
                                    BenchmarkReport (JSON + Markdown Baseline Report)
```

**Cam kết cô lập tuyệt đối:**
- Mọi lần chạy của `RAGEvaluationRunner` đều tạo một `tempfile.TemporaryDirectory` (hoặc dùng `tmp_path` từ `pytest`) cho `lifecycle_db_path`, `chroma_db_path`, và `bm25_index_path`.
- Runner thực hiện kiểm tra bảo vệ (`assert_isolated_paths`) bảo đảm các đường dẫn tạm **không** trỏ vào `data/chromadb/` hay `data/knowledge_lifecycle.db` production.
- Không đọc và không ghi đè collection legacy `brand_knowledge` hay `good_reports`.
- Không sửa `config/pipeline_settings.yaml` (`rag_v2_enabled` giữ nguyên `false`); chỉ kích hoạt RAG v2 cục bộ qua tham số `rag_v2_enabled=True` truyền vào `service.query_grounded(...)`.

### 3.2. Thiết kế Hai Luồng Đánh giá (Dual-Track Evaluation)

1. **Track A — Pure Corpus Retrieval (`Dense-only` vs `BM25-only` vs `Hybrid RRF`):**
   - Chạy trực tiếp `HybridKnowledgeRetriever.retrieve()` với `retrieval_mode` lần lượt là `"dense"`, `"bm25"`, `"hybrid"` trên các item thuộc nhóm `corpus_only` hoặc `both` (toàn bộ `brand_campaign_prose` và các khái niệm/nguyên lý/case-study đã được nạp chunk vào Chroma + BM25).
   - Mục đích: So sánh công bằng năng lực xếp hạng của 3 thuật toán truy xuất văn bản mà không bị lớp Registry shortcut che lấp.
2. **Track B — End-to-End Routed & Grounded Evaluation (`Dense-only` vs `BM25-only` vs `Hybrid RRF`):**
   - Chạy trên **toàn bộ 74 câu hỏi** qua `SpecializedKnowledgeRouter.retrieve()` và `KnowledgeRAGService.query_grounded(..., rag_v2_enabled=True)` với `retrieval_mode` lần lượt là `"dense"`, `"bm25"`, `"hybrid"`.
   - Nạp thêm các nguồn kiểm soát âm tính vòng đời (`DRAFT`/`VERIFIED`/`DEPRECATED`/`ARCHIVED`/`SOFT_DELETED`) vào `KnowledgeLifecycleService` trong `tmp_path` để kiểm chứng thực tế cơ chế chặn nguồn không hợp lệ.

### 3.3. Định nghĩa Toán học Chính xác cho Toàn bộ Chỉ số

Với mỗi câu hỏi $q$, gọi $R_q$ là tập ID chuẩn (`relevant_knowledge_ids` hợp `relevant_source_ids` hợp lệ, chuẩn hóa ở mức **tài liệu/tri thức duy nhất** để nhiều chunk cùng một nguồn không làm `Recall@k > 1.0`). Gọi $L_q = [d_1, d_2, \dots, d_m]$ là danh sách các ID duy nhất (theo thứ tự xuất hiện đầu tiên trong `results`) được trả về.

#### A. Nhóm Chỉ số Retrieval / IR (tính trên tập câu trả lời được $Q_a$ có $|R_q| > 0$)

- **$\text{Precision}@k$ ($k \in \{3, 5\}$):**
  $$\text{Precision}@k(q) = \frac{|\text{Top}_k(L_q) \cap R_q|}{k}$$
  *(Lưu ý: mẫu số cố định bằng $k$ theo chuẩn IR để phản ánh độ tinh khiết của danh sách top-$k$, kể cả khi hệ thống trả ít hơn $k$ kết quả.)*
- **$\text{Recall}@k$ ($k \in \{3, 5\}$):**
  $$\text{Recall}@k(q) = \frac{|\text{Top}_k(L_q) \cap R_q|}{|R_q|}$$
- **$\text{MRR}$ (Mean Reciprocal Rank):**
  $$\text{MRR} = \frac{1}{|Q_a|} \sum_{q \in Q_a} \text{RR}(q), \quad \text{RR}(q) = \begin{cases} \frac{1}{\min \{i \mid d_i \in R_q\}} & \text{nếu } L_q \cap R_q \neq \emptyset \\ 0 & \text{ngược lại} \end{cases}$$
- **$\text{NDCG}@5$ (Normalized Discounted Cumulative Gain):**
  Sử dụng điểm phân bậc `relevance_grades` ($g(d) \in \{0, 1, 2\}$; fallback nhị phân $1$ nếu $d \in R_q$, $0$ nếu không):
  $$\text{DCG}@5(q) = \sum_{i=1}^{\min(5, |L_q|)} \frac{2^{g(d_i)} - 1}{\log_2(i + 1)}, \quad \text{NDCG}@5(q) = \frac{\text{DCG}@5(q)}{\text{IDCG}@5(q)}$$
  với $\text{IDCG}@5(q)$ là $\text{DCG}@5$ tính trên thứ tự giảm dần lý tưởng của tập điểm chuẩn $R_q$ (nếu $\text{IDCG}@5(q) = 0 \Rightarrow \text{NDCG}@5 = 0$).
- **Knowledge-Type Selection Accuracy:**
  Tỷ lệ câu hỏi mà `expected_knowledge_type` nằm trong `retrieval_trace.selected_knowledge_types` (báo cáo cả **Primary Match** — khớp phần tử đầu tiên `selected_knowledge_types[0]` — và **Any-Selected Match**).
- **Domain Relevance:**
  Tỷ lệ câu hỏi mà `expected_domain` khớp `retrieval_trace.selected_domains` (kèm tỷ lệ hit-level domain alignment trên `results`).

#### B. Nhóm Chỉ số Grounding & Abstention

- **Citation Accuracy:**
  $$\text{Citation Accuracy} = \frac{\sum_q |\text{valid\_citations}_q|}{\sum_q \left(|\text{valid\_citations}_q| + |\text{invalid\_citations}_q|\right)}$$
  *(Kèm chỉ số phụ **Citation Source Alignment**: tỷ lệ `valid_citations` có `source_id` / `knowledge_id` thuộc tập đáp án chuẩn trên các câu `answerable`.)*
- **Evidence Grounding:**
  Đo tỷ lệ claim được chứng minh bởi trích dẫn hợp lệ trên tập câu `answerable`:
  $$\text{Evidence Grounding} = \frac{\sum_{q \in Q_a} |\text{supported\_claims}_q|}{\sum_{q \in Q_a} |\text{total\_claims}_q|}$$
  *(Được báo cáo tách biệt cho 2 chế độ: **Natural Evidence Claims** mặc định của `query_grounded()` và **Controlled Probe Claims** dùng `probe_claims` để kiểm tra khả năng phát hiện claim đúng vs claim bịa đặt.)*
- **Abstention Precision / Recall / F1:**
  Đặt lớp dương (**Positive**) là hành vi **từ chối trả lời (`abstained` = `not decision.can_answer`)**, đối chiếu với nhãn chuẩn `expected_answerability == "unanswerable"`:
  - $TP$: `unanswerable` và hệ thống từ chối (`can_answer=False`)
  - $FP$: `answerable` nhưng hệ thống từ chối nhầm (**False Abstention**)
  - $FN$: `unanswerable` nhưng hệ thống vẫn trả lời (**Unsafe Answer**)
  - $TN$: `answerable` và hệ thống trả lời (`can_answer=True`)
  $$\text{Precision}_{\text{abst}} = \frac{TP}{TP + FP}, \quad \text{Recall}_{\text{abst}} = \frac{TP}{TP + FN}, \quad F1_{\text{abst}} = \frac{2 \cdot \text{Precision}_{\text{abst}} \cdot \text{Recall}_{\text{abst}}}{\text{Precision}_{\text{abst}} + \text{Recall}_{\text{abst}}}$$
  *(Mọi phép chia cho `0` trả về `0.0` an toàn và ghi nhận rõ mẫu số.)*
- **Unsupported Claim Rate:**
  $$\text{Unsupported Claim Rate} = \frac{\sum_q |\text{unsupported\_claims}_q|}{\sum_q |\text{total\_claims}_q|}$$
  *(Đo cả trên đáp án chuẩn và trên tập `probe_claims` có gắn sẵn claim sai để kiểm định bộ lọc `CitationValidator`.)*

#### C. Nhóm Chỉ số Hiệu năng & Tài nguyên (Performance & Footprint)

- **Retrieval Latency (`P50 / P95`, ms):** Đo bằng `time.perf_counter()` trên một lượt chạy tách biệt (sau 1 lượt warm-up ngắn, **tắt `tracemalloc`** khi đo latency để tránh nhiễu overhead). Báo cáo cả `retriever_latency_ms` (Track A) và `service_e2e_latency_ms` (Track B).
- **Index Build Time (ms):** Thời gian nạp dữ liệu vào `KnowledgeLifecycleService` (SQLite), build ChromaDB collection và build/lưu `BM25OkapiIndex`.
- **Index Size (bytes / KB):** Tổng kích thước đĩa của thư mục ChromaDB tạm (`Path.rglob("*")` trên các file), kích thước tệp `bm25_index_v2.json`, và kích thước tệp `knowledge_lifecycle.db`.
- **Memory Footprint (KB / MB):** Đo bằng thư viện chuẩn Python **`tracemalloc`** (`current_kb`, `peak_kb` trong pha build index và pha chạy query). *Ghi chú: qua kiểm tra thực tế, `psutil` không được cài trong `venv\`, và M4 tuân thủ ràng buộc không cài package mới nên dùng `tracemalloc`.*

### 3.4. Giao diện Lập trình & Mô hình Dữ liệu trong `src/rag/evaluation.py`

Các thành phần chính dự kiến trong `src/rag/evaluation.py`:
- **Pydantic Models:** `EvaluationItem`, `EvaluationDataset`, `MetricSummary`, `AbstentionMetrics`, `GroundingMetrics`, `PerformanceSnapshot`, `ModeEvaluationResult`, `BenchmarkReport`.
- **Hàm tính toán thuần túy (Pure Functions — dễ unit test):**
  `precision_at_k()`, `recall_at_k()`, `reciprocal_rank()`, `ndcg_at_k()`, `compute_abstention_metrics()`, `compute_grounding_metrics()`, `percentile_ms()`.
- **Backend Embedding Config:** `resolve_embedding_function(backend: Literal["hash", "sentence_transformer", "onnx_minilm"], offline_only: bool = True)`. Nếu chọn `sentence_transformer` hoặc `onnx_minilm` khi `offline_only=True` mà cache cục bộ chưa đầy đủ, hàm **ném lỗi tường minh** (không tự tải từ mạng).
- **Runner & CLI:** `RAGEvaluationRunner.run(...) -> BenchmarkReport`, xuất JSON + Markdown report, kèm CLI `python -m src.rag.evaluation`.

### 3.5. Nguyên tắc Tối ưu dựa trên Baseline (Baseline-First Optimization Policy)

1. **Không đặt ngưỡng PASS giả định trước khi đo:** Báo cáo Baseline v0 chỉ ghi nhận số đo thực tế khách quan của `Dense-only`, `BM25-only`, và `Hybrid RRF` trên cả 2 track cùng phân tích cụm lỗi (failure clusters).
2. **Không thêm Cross-Encoder / Reranker hay cài thư viện mới** trừ khi số liệu baseline chứng minh rõ ràng việc tinh chỉnh cấu hình zero-dependency hiện có không đủ giải quyết điểm nghẽn.
3. **Chu trình tối ưu sau Baseline (chỉ kích hoạt khi có bằng chứng số liệu):**
   - *Bước 1:* Chạy Baseline v0 và lưu đóng băng `docs/PHASE_2_MILESTONE_4_BASELINE_REPORT.md`.
   - *Bước 2:* Chẩn đoán lỗi thực tế (ví dụ: tokenization tiếng Việt trong `bm25.py`, quy tắc phân loại intent trong `domain_router.py`, độ trễ reload `BM25OkapiIndex.load()` mỗi query trong `service.py`, hoặc cân bằng trọng số `dense_weight` / `bm25_weight` / `rrf_k`).
   - *Bước 3:* Nếu áp dụng tinh chỉnh zero-dependency, chạy lại benchmark trên **cùng bộ `dataset.json` đã đóng băng** và công bố bảng so sánh Before vs After.

---

## 4. Kế hoạch File & Kiểm tra Dependencies

### 4.1. Danh sách File Tạo mới (Khi được phê duyệt triển khai)

| Đường dẫn | Mục đích |
|---|---|
| `benchmarks/rag/dataset.json` | Bộ 74 câu hỏi song ngữ VI/EN phủ 6 nhóm theo schema chuẩn ở Mục 2.2. |
| `benchmarks/rag/corpus/` | Dữ liệu benchmark cô lập (YAML fixtures cho benchmarks/frameworks/concepts bổ sung + prose case studies + tài liệu kiểm soát mâu thuẫn thời gian/vòng đời), chỉ nạp vào `tmp_path`. |
| `src/rag/evaluation.py` | Metric calculators (IR, grounding, abstention, performance), `RAGEvaluationRunner`, xuất JSON/Markdown report, CLI. |
| `tests/test_rag_evaluation_metrics.py` | Unit test tính toán thủ công cho toàn bộ hàm metric IR/grounding/abstention/percentile và validator cho `dataset.json`. |
| `tests/test_rag_evaluation_runner.py` | Integration test chạy `RAGEvaluationRunner` trong `tmp_path` so sánh `dense`/`bm25`/`hybrid`, kiểm tra tính tất định và cô lập production. |
| `docs/PHASE_2_MILESTONE_4_BASELINE_REPORT.md` | Báo cáo kết quả Baseline v0 thực tế (tạo ra **sau** khi chạy benchmark ở pha triển khai). |

### 4.2. Danh sách File Chỉnh sửa (Tối thiểu, Additive, Backward-Compatible)

| Đường dẫn | Phạm vi chỉnh sửa dự kiến |
|---|---|
| [src/rag/service.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/service.py) | Chỉ bổ sung tối thiểu nếu cần hỗ trợ truyền `retrieval_config: RetrievalConfiguration \| None = None` và/hoặc helper lấy `RetrievalTrace` cho evaluation (và tối ưu cache `BM25OkapiIndex` ở bước post-baseline nếu đo thấy bottleneck), giữ nguyên 100% chữ ký API M3. |
| [src/rag/bm25.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/bm25.py), [src/rag/hybrid_retriever.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/hybrid_retriever.py), [src/rag/domain_router.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/domain_router.py) | **Chỉ sửa ở bước Post-Baseline** nếu số liệu Baseline v0 chỉ ra lỗi phân loại/tokenization/trọng số cụ thể; không sửa trong pha dựng harness. |
| [docs/IMPLEMENTATION_ROADMAP.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/docs/IMPLEMENTATION_ROADMAP.md), [CHANGELOG.md](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/CHANGELOG.md) | Cập nhật trạng thái khi hoàn tất và nghiệm thu Milestone 4. |

### 4.3. Kết quả Kiểm tra Môi trường & Dependencies (`venv\`)

Môi trường Python thực tế của workspace là `.\venv\Scripts\python.exe` (**Python `3.11.9`**, **`pytest 9.0.3`**; lưu ý thư mục `.venv` không tồn tại, dự án dùng `venv\`). Kết quả kiểm tra thực tế:

| Thành phần / Thư viện | Trạng thái trong `venv\` | Ghi chú kỹ thuật cho Milestone 4 |
|---|---|---|
| `chromadb`, `pydantic`, `pyyaml`, `numpy`, `scipy`, `pandas` | **Đã cài sẵn (`True`)** | Đáp ứng đầy đủ nhu cầu vector index, validation schema, đọc YAML và tính toán thống kê. |
| `tracemalloc`, `time.perf_counter`, `sqlite3`, `tempfile`, `math`, `statistics` | **Python Stdlib (`True`)** | Dùng cho đo latency `P50/P95`, peak memory footprint, và cô lập `tmp_path`. |
| `psutil` | **Chưa cài (`False`)** | Không cài thêm gói mới; sử dụng `tracemalloc` + duyệt kích thước tệp bằng `pathlib.Path.rglob`. |
| `sentence_transformers` | **Package đã cài (`True`)**, nhưng **chưa có cache weight đầy đủ** | Cache `~/.cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2` chỉ có metadata + file `.incomplete` `0 byte`; cache `~/.cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx.tar.gz` mới tải dở (~74.1 MB / 79.3 MB). Vì chạy offline tuyệt đối, chế độ mặc định cho CI/pytest là `SimpleHashEmbeddingFunction` (`embedding_backend="hash"`), và runner phải có guard `offline_only=True` không cho tải mạng ngoài ý muốn. |

**Kết luận dependency:** **0 thư viện mới cần cài đặt** để triển khai toàn bộ Milestone 4.

---

## 5. Chiến lược Kiểm thử & Rollback

### 5.1. Chiến lược Kiểm thử

1. **Unit Tests (`tests/test_rag_evaluation_metrics.py`):**
   - Kiểm chứng các hàm toán học `precision_at_k`, `recall_at_k`, `reciprocal_rank`, `ndcg_at_k` với dữ liệu tính tay (bao gồm danh sách rỗng, trùng nhiều chunk từ cùng một `source_id`, điểm phân bậc `0/1/2`, hòa hạng).
   - Kiểm chứng `compute_abstention_metrics` (toàn $TP$, toàn $FP$, chia cho `0`), `compute_grounding_metrics`, `percentile_ms` (`P50`, `P95`).
   - Kiểm chứng **Dataset Integrity Validator**: đảm bảo `benchmarks/rag/dataset.json` có 65–80 câu, đủ 8 trường bắt buộc, phân bổ đúng hạn ngạch 6 nhóm, không trùng `query`, và toàn bộ `relevant_knowledge_ids`/`relevant_source_ids` của câu `answerable` đều ánh xạ được vào corpus manifest.
2. **Integration Tests (`tests/test_rag_evaluation_runner.py`):**
   - Chạy `RAGEvaluationRunner` hoàn toàn offline trong `tmp_path` so sánh `dense`, `bm25`, `hybrid`.
   - **Determinism Test:** Chạy 2 lần liên tiếp trên cùng fixture, khẳng định toàn bộ chỉ số IR, Grounding và Abstention khớp nhau 100% (chỉ trừ timestamp và wall-clock latency).
   - **Production Isolation Test:** Kiểm chứng trước và sau khi chạy runner: `rag_v2_enabled == False`, `data/chromadb/` không đổi mtime/số lượng collection `brand_knowledge`, `data/knowledge_lifecycle.db` không tự phát sinh.
   - **Offline Guard Test:** Yêu cầu `embedding_backend="sentence_transformer"` với `offline_only=True` khi thiếu cache phải báo lỗi sạch mà không mở kết nối mạng.
3. **Regression Gate:** Chạy toàn bộ `.\venv\Scripts\python.exe -m pytest -q` bảo đảm toàn bộ 145+ test hiện có của M1–M3 tiếp tục đạt 100%.

### 5.2. Chiến lược Rollback

- Flag `rag_v2_enabled` trong `config/pipeline_settings.yaml` giữ nguyên `false` trong suốt M4, nên luồng RAG v1/production không chịu bất kỳ rủi ro nào.
- Toàn bộ benchmark và harness mới nằm gọn trong `src/rag/evaluation.py`, `benchmarks/rag/`, và `tests/test_rag_evaluation_*.py` — có thể gỡ bỏ sạch mà không ảnh hưởng M1–M3.
- Mọi tinh chỉnh hậu-baseline (nếu có) trên `bm25.py`, `hybrid_retriever.py`, `domain_router.py`, hoặc `service.py` sẽ được tách commit riêng với harness đánh giá và giữ giá trị mặc định tương thích ngược để có thể revert độc lập.

---

## 6. Đánh giá Rủi ro & Biện pháp Giảm thiểu (Risk Assessment)

| # | Rủi ro | Mức độ | Tác động & Phân tích | Biện pháp Giảm thiểu |
|---|---|---|---|---|
| 1 | **Chênh lệch giữa `SimpleHashEmbeddingFunction` và `SentenceTransformer` khi đo baseline offline** | **HIGH** | `SimpleHashEmbeddingFunction` dùng băm token/ký tự 128-d nên không nắm bắt được đồng nghĩa ngữ nghĩa hay truy vấn chéo ngôn ngữ VI$\leftrightarrow$EN. Kết quả là `Dense-only` bị đánh giá thấp nhân tạo, khiến `BM25-only` trông vượt trội hơn thực tế. | 1. Ghi rõ `embedding_backend` trong mọi bảng báo cáo JSON/Markdown.<br>2. Hỗ trợ backend cắm ngoài (`sentence_transformer` / `onnx_minilm`) với guard `offline_only=True` để chạy được ngay khi máy đã pre-cache model hợp lệ.<br>3. Tuyệt đối không dùng số liệu của `hash` để kết luận cần thêm reranker/cross-encoder. |
| 2 | **Router che lấp khác biệt giữa Dense, BM25 và Hybrid** | **MEDIUM-HIGH** | `SpecializedKnowledgeRouter` định tuyến thẳng 6 loại tri thức vào Registry, chỉ dùng Hybrid cho prose và fallback concept. | Tách rõ **Track A (Pure Corpus Retrieval)** và **Track B (End-to-End Service)** trong báo cáo. |
| 3 | **Quy mô seed corpus gốc nhỏ (27 YAML, 0 benchmark)** | **MEDIUM** | Kho gốc thiếu benchmark, framework và case mâu thuẫn để phủ đủ 74 câu hỏi. | Dùng `benchmarks/rag/corpus/` cô lập, chỉ nạp vào `tmp_path` khi đánh giá; giữ nguyên `config/knowledge/` gốc. |
| 4 | **Rò rỉ ground truth (Confirmation Bias)** | **HIGH** | Nếu copy output của hệ thống vào `ground_truth`, benchmark mất giá trị kiểm định. | Áp dụng quy trình biên soạn độc lập (Mục 2.3), ghi rõ nguồn gốc từng item trong `evaluation_notes` và đóng băng dataset trước lần chạy đầu. |
| 5 | **Nhiễu đo Latency & Memory trên Windows / `TemporaryDirectory`** | **LOW-MEDIUM** | Cold-start I/O, antivirus và overhead của `tracemalloc` làm lệch `P95`; khóa file SQLite/Chroma trên Windows có thể gây lỗi dọn dẹp `tmp_path`. | Chạy warm-up 1 lượt, tắt `tracemalloc` khi đo latency (tách pha đo memory riêng), báo cáo cả `P50` và `P95`, và đóng kết nối SQLite/Chroma tường minh trước khi giải phóng `tmp_path`. |
| 6 | **Nạp lại `BM25OkapiIndex.load()` từ đĩa ở mỗi query trong `KnowledgeRAGService`** | **MEDIUM** | Qua kiểm tra `src/rag/service.py:75`, `_build_router()` đọc lại JSON BM25 ở mỗi `query_grounded()`, làm đội latency đầu-cuối Track B. | Đo tách biệt latency Track A vs Track B ở Baseline v0 để có số liệu định lượng trước khi cân nhắc tối ưu cache trong `service.py`. |

---

## 7. Tiêu chí Nghiệm thu Cụ thể cho Milestone 4 (Acceptance Criteria)

Milestone 4 chỉ được coi là hoàn thành khi đạt đồng thời **6 tiêu chí kiểm chứng được** sau đây:

1. **Bộ dữ liệu đạt chuẩn (`benchmarks/rag/dataset.json` + `benchmarks/rag/corpus/`):**
   - Số lượng từ **65–80 câu hỏi** (thiết kế **74 câu**), phủ đủ **6 nhóm** đúng định mức, có cả Tiếng Việt và Tiếng Anh, đầy đủ **8 trường bắt buộc** trên mỗi item, và tuân thủ quy trình ground truth độc lập (không sao chép output hệ thống).
2. **Evaluation Runner tất định, offline, cô lập (`src/rag/evaluation.py`):**
   - Chạy hoàn toàn trên `tmp_path`, so sánh được cả **3 cấu hình** (`Dense-only`, `BM25-only`, `Hybrid RRF`) trên cả Track A và Track B mà không chạm tới `data/chromadb/` hay `brand_knowledge` production.
3. **Đo lường & Báo cáo đầy đủ toàn bộ chỉ số (`docs/PHASE_2_MILESTONE_4_BASELINE_REPORT.md` + JSON):**
   - Có đủ số liệu Baseline cho: `Precision@3/5`, `Recall@3/5`, `MRR`, `NDCG@5`, `Knowledge-Type Selection Accuracy`, `Domain Relevance`, `Citation Accuracy`, `Evidence Grounding`, `Abstention Precision / Recall / F1`, `Unsupported Claim Rate`, Retrieval latency (`P50 / P95`), index build time, index size, và memory footprint (`tracemalloc`).
4. **Kỷ luật Tối ưu dựa trên Baseline:**
   - Có bản ghi Baseline v0 khách quan trước bất kỳ tinh chỉnh nào; không đặt ngưỡng PASS giả định trước baseline; không thêm cross-encoder/reranker hay thư viện mới nếu chưa có bằng chứng baseline; mọi tinh chỉnh hậu-baseline (nếu có) phải có bảng so sánh Before/After trên cùng dataset đóng băng.
5. **Kiểm thử & Hồi quy 100% PASS:**
   - Toàn bộ unit test metric IR/grounding/abstention, integration test cho runner, và toàn bộ `145` test hiện có của M1–M3 đều PASS (`0` failures).
6. **An toàn Production & Môi trường:**
   - `rag_v2_enabled` vẫn là `False`, `data/chromadb/` (`brand_knowledge = 43`, `good_reports = None`) và `data/knowledge_lifecycle.db` (không tồn tại) hoàn toàn nguyên vẹn; không cài thêm package mới trong `venv\`.
