# Phase 2 — Milestone 4: RAG Evaluation Baseline & Post-Optimization Report

- **Generated At (Baseline v0):** `2026-12-03T08:16:08+00:00` (`benchmarks/rag/results/baseline_v0.json`)
- **Dataset:** `benchmarks/rag/dataset.json` (`dataset_version=1.0.0`, **74** items, frozen prior to Baseline v0)
- **Embedding Backend:** `hash` (`SimpleHashEmbeddingFunction`, `offline_only=True`)
- **Isolation:** `TemporaryDirectory` (`tmp_path` — 0 production writes; `rag_v2_enabled=False`)

> [!IMPORTANT]
> **Lưu ý về Embedding Backend (`hash`):** Toàn bộ số liệu dưới đây được đo offline bằng `SimpleHashEmbeddingFunction` (128-d deterministic hash projection, không phải semantic embedding thật như `all-MiniLM-L6-v2` do cache model cục bộ chưa hoàn chỉnh). Vì vậy, điểm `Dense-only` ở các câu paraphrase/song ngữ phản ánh đặc trưng băm từ vựng chứ **không** đại diện cho năng lực semantic dense embedding thực tế; **không** dùng số liệu này để hạ `dense_weight` hay thêm reranker.

---

## 1. Index Build Time, Disk Size & Memory Footprint (`tracemalloc`)

*(Đo từ `baseline_v0.json`; `psutil` không cài đặt trong `venv\`, sử dụng Python stdlib `tracemalloc` trong pha đo tách biệt với pha đo latency).*

| Metric | Baseline v0 | Post-Opt v1 |
|---|---:|---:|
| Published Sources / Indexed Chunks | 15 sources / 42 chunks | 15 sources / 42 chunks |
| Lifecycle Ingest Time | 10,439.35 ms | ~10,400 ms |
| Dense Chroma Index Time | 196.31 ms | ~196 ms |
| BM25 Build + Save Time | 323.50 ms | ~320 ms |
| Total Build Time | 10,959.16 ms | ~10,900 ms |
| ChromaDB Size | 971.01 KB (994,313 B) | 971.01 KB |
| BM25 JSON Size | 182.85 KB (187,237 B) | 182.85 KB |
| Lifecycle SQLite Size | 148.00 KB (151,552 B) | 148.00 KB |
| Build Peak Memory (`tracemalloc`) | 8,680.55 KB | ~8.6 MB |
| Query Peak Memory (`tracemalloc`) | 1,027.95 KB | ~1.0 MB |

---

## 2. Baseline v0 Results (Trước Tối ưu)

### 2.1. Track A — Pure Corpus Retrieval (`HybridKnowledgeRetriever`, 20 Answerable Prose/Concept Queries)

| Mode | P@3 | P@5 | R@3 | R@5 | MRR | NDCG@5 | P50 (ms) | P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `dense` (`hash`) | 0.3500 | 0.2200 | 0.7500 | 0.8000 | 0.8375 | 0.7581 | 52.73 | 139.83 |
| `bm25` | 0.4000 | 0.2400 | 0.9000 | 0.9000 | 0.9750 | 0.9167 | 1.07 | 1.43 |
| `hybrid` (RRF) | 0.3833 | 0.2300 | 0.8500 | 0.8500 | 0.9167 | 0.8175 | 34.10 | 40.57 |

### 2.2. Track B — End-to-End Routed & Grounded Service (`KnowledgeRAGService`, 74 Queries / 56 Answerable)

| Mode | P@3 | P@5 | R@3 | R@5 | MRR | NDCG@5 | KT Acc (1st / Any) | Domain Acc | P50 (ms) | P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `dense` | 0.2024 | 0.1250 | 0.4792 | 0.4970 | 0.4985 | 0.4470 | 0.4459 / 0.5000 | 0.3919 | 23.87 | 113.44 |
| `bm25` | 0.2024 | 0.1250 | 0.4792 | 0.4970 | 0.4985 | 0.4506 | 0.4459 / 0.5000 | 0.3919 | 21.85 | 81.99 |
| `hybrid` | 0.2024 | 0.1250 | 0.4792 | 0.4970 | 0.4985 | 0.4470 | 0.4459 / 0.5000 | 0.3919 | 16.56 | 85.86 |

### 2.3. Grounding & Abstention Metrics — Baseline v0 (Track B)

| Mode | Citation Acc | Source Align | Evid. Grounding | Unsup. Claim Rate | Probe Acc | Abst. Prec | Abst. Rec | Abst. F1 | False Abst. | Unsafe Ans. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `dense` | 1.0000 | 0.2286 | 1.0000 | 0.0000 | 0.5455 | 0.3810 | 0.4444 | 0.4103 | 0.2321 | 0.5556 |
| `bm25` | 1.0000 | 0.2326 | 1.0000 | 0.0000 | 0.5455 | 0.3500 | 0.3889 | 0.3684 | 0.2321 | 0.6111 |
| `hybrid` | 1.0000 | 0.2286 | 1.0000 | 0.0000 | 0.5455 | 0.3636 | 0.4444 | 0.4000 | 0.2500 | 0.5556 |

---

## 3. Phân tích Cụm lỗi từ Baseline v0 (Failure Cluster Analysis)

Phân tích trực tiếp từng bản ghi lỗi theo `KnowledgeType` và `category` trên `baseline_v0.json` đã chỉ ra **3 nguyên nhân gốc cụ thể (không liên quan đến `SimpleHashEmbeddingFunction`):**

1. **`domain_router.py` — Lỗi tiền xử lý & thứ tự ưu tiên `classify_intent()` + `_exact_registry_matches()`:**
   - **Substring `"tính "` khớp nhầm `"tính năng"`:** Câu hỏi chiến dịch `M4-PROSE-01` (*"...tính năng camera nào?"*) bị định tuyến nhầm sang `FORMULA`.
   - **`METRIC` chiếm quyền ưu tiên quá cao:** Các từ khóa `"ctr"`, `"roas"`, `"roi"`, `"asp"`, `"aov"`, `"metric"` chạy trước `DECISION_RULE`, `BENCHMARK`, `FRAMEWORK`, và `TERMINOLOGY`, làm sai định tuyến hàng loạt câu `CONCEPT/TERMINOLOGY` (`M4-CONC-01`, `07`, `09`, `10`, `12`), `FRAMEWORK` (`M4-FW-03`, `10`), `DECISION_RULE` (`M4-RULE-01`), và `BENCHMARK` (`M4-RULE-06`, `09`).
   - **Lọc `BEST_PRACTICE` mặc định che mất `CASE_STUDY` và `PRINCIPLE`:** Khi câu hỏi prose (chiến dịch, KOL review, số liệu bán hàng, cặp tài liệu mâu thuẫn `M4-ABST-08/09`) rơi vào fallback `best_practice_hybrid`, bộ lọc `knowledge_types=[BEST_PRACTICE]` loại bỏ toàn bộ tài liệu `CASE_STUDY` và `PRINCIPLE` khỏi Hybrid retriever.
   - **`_exact_registry_matches()` bỏ sót `framework.stp`:** Chuỗi `"stp"` không khớp được trong `Segmentation, Targeting, and Positioning (STP)` vì ranh giới dấu ngoặc đơn ở token overlap, dẫn đến trả danh sách mặc định bị cắt ở top-5 (`M4-FW-02`, `M4-FW-08`).

2. **`abstention.py` — False Positives trên Định nghĩa Công thức & Mâu thuẫn Prose:**
   - **Từ chối nhầm câu hỏi định nghĩa/công thức (`M4-FORM-02`, `07`, `08`, `M4-RULE-01`, `06`):** `_UNSUPPORTED_METRIC_PATTERNS` kích hoạt `UNSUPPORTED_BY_DATA` ngay cả khi người dùng chỉ hỏi công thức/định nghĩa (`What is the formula for AOV?`, `Why must Conversion-to-Reach Ratio not be called CTR?`).
   - **Báo nhầm `CONFLICTING_EVIDENCE` trên prose bình thường (`M4-PROSE-02`, `04`, `05`, `09`, `12`, `14`, `15`, `16`):** `_detect_conflicts()` kích hoạt xung đột số học khi 2 tài liệu prose bất kỳ cùng nhắc `"2026"` và `"smartphone"` với các con số khác nhau (ví dụ `3500 nits` vs `1,500 máy`).

3. **`service.py` — Chi phí đọc đĩa lặp lại ở mỗi query:**
   - Track A `bm25` đạt `P50 = 1.07 ms`, trong khi Track B `bm25` bị đội lên `P50 = 21.85 ms` (**gấp 20 lần**) do `KnowledgeRAGService._build_router()` gọi `BM25OkapiIndex.load()` từ đĩa và khởi tạo mới `DenseChromaRetriever` trên mỗi truy vấn.

4. **Khoảng trống còn lại đã ghi nhận (Known Remaining Limitations):**
   - Với các câu hỏi `unanswerable` hỏi về thực thể không có trong corpus (`TET2024FIX` đã `DEPRECATED`, `VOUCHER2023LEGACY` đã `ARCHIVED`, `Q4 2027` chưa xảy ra), khi gọi `query_grounded(..., claims=None)` mà không truyền `claims`, dịch vụ tự sinh claim từ chính các hit liên quan thấp được trả về nên `CitationValidator` xác nhận hợp lệ nội tại — đây là bài toán **Query-to-Evidence Relevance Gating** ngoài phạm vi chỉnh sửa tối giản M4 và cần theo dõi ở Phase 3 / LLM synthesis integration.

---

## 4. Tối ưu Hậu-Baseline (`post_opt_v1.json`) — So sánh Before vs After

Các chỉnh sửa zero-dependency đã áp dụng (giữ nguyên 100% `dataset.json`, giữ nguyên `dense_weight=0.5`, `bm25_weight=0.5`, `rrf_k=60`):
- [service.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/service.py): Cache `BM25OkapiIndex` theo chữ ký file `(mtime_ns, st_size)` và tái sử dụng `DenseChromaRetriever`.
- [domain_router.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/domain_router.py): Sửa ranh giới từ (`\btính\b`), sửa thứ tự ưu tiên `classify_intent()`, bổ sung nhận diện `short_id` trong `_exact_registry_matches()`, và mở rộng prose fallback sang `[BEST_PRACTICE, CASE_STUDY, PRINCIPLE]`.
- [abstention.py](file:///d:/01_Projects_And_Code/AI_And_RAG_Projects/01_AI%20Agent%20System%20for%20Marketing%20and%20Reporting%20Automation/src/rag/abstention.py): Miễn trừ câu hỏi định nghĩa/công thức khỏi `UNSUPPORTED_BY_DATA` khi không yêu cầu tính toán cột thiếu; siết điều kiện `_detect_conflicts()` yêu cầu trùng metric hoặc trùng `(channel, period)` + `>= 4` từ chung.

### Bảng So sánh Before (`baseline_v0`) vs After (`post_opt_v1`)

| Track / Mode | Metric | Baseline v0 | Post-Opt v1 | Delta |
|---|---|---:|---:|---:|
| **Track A (`bm25`)** | `Recall@5` / `MRR` / `NDCG@5` | 0.9000 / 0.9750 / 0.9167 | 0.9000 / 0.9750 / 0.9167 | `0.0000` (No regression) |
| **Track A (`dense`)** | `Recall@5` / `MRR` / `NDCG@5` | 0.8000 / 0.8375 / 0.7581 | 0.8000 / 0.8375 / 0.7581 | `0.0000` (No regression) |
| **Track A (`hybrid`)** | `Recall@5` / `MRR` / `NDCG@5` | 0.8500 / 0.9167 / 0.8175 | 0.8500 / 0.9167 / 0.8175 | `0.0000` (No regression) |
| **Track B (`hybrid`)** | `Precision@3` / `Precision@5` | 0.2024 / 0.1250 | **0.3036 / 0.1893** | **+0.1012 / +0.0643** |
| **Track B (`hybrid`)** | `Recall@3` / `Recall@5` | 0.4792 / 0.4970 | **0.7440 / 0.7798** | **+0.2648 / +0.2828** |
| **Track B (`hybrid`)** | `MRR` / `NDCG@5` | 0.4985 / 0.4470 | **0.7530 / 0.7102** | **+0.2545 / +0.2632** |
| **Track B (`hybrid`)** | `KT Acc (Primary / Any)` | 0.4459 / 0.5000 | **0.7297 / 0.7973** | **+0.2838 / +0.2973** |
| **Track B (`hybrid`)** | `Citation Source Alignment` | 0.2286 | **0.4539** | **+0.2253** |
| **Track B (`hybrid`)** | `Abstention Precision / Recall / F1` | 0.3636 / 0.4444 / 0.4000 | **0.7333 / 0.6111 / 0.6667** | **+0.3697 / +0.1667 / +0.2667** |
| **Track B (`hybrid`)** | `False Abstention Rate` | 0.2500 | **0.0714** | **-0.1786** |
| **Track B (`bm25`)** | `Latency P50` | 21.85 ms | **9.92 ms** | **-54.6%** |
| **Track B (`hybrid`)** | `Latency P50` | 16.56 ms | **11.16 ms** | **-32.6%** |
