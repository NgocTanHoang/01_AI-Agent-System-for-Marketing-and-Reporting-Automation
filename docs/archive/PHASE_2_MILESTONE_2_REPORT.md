# Phase 2 — Milestone 2 Report: Pure-Python BM25, Hybrid RRF & Specialized Retrieval

**Report Date:** 2026-12-03  
**Milestone:** Phase 2 — Milestone 2 (`M2.1`–`M2.8`)  
**Environment:** Local `venv\` (`Python 3.11.9`, `pytest 9.0.3`, `chromadb 1.1.1`, `pydantic 2.11.10`), NO `rank_bm25`, NO new pip packages, NO Docker, NO live LLM calls (`ENABLE_MOCK_LLM=true`).  
**Data Protection Verified:** Legacy `brand_knowledge` (`43` chunks) and `good_reports` (`None`) in `data/chromadb/` remain untouched; `RAG_V2_ENABLED` remains `False` in `src/config.py`; `.env` and `data/raw/` untouched.

---

## 1. Architecture & Data Flow

```text
RetrievalRequest
   │
   ▼
[SpecializedKnowledgeRouter] (src/rag/domain_router.py + src/core/knowledge/)
   ├── FORMULA / METRIC ──► Registry-only + deterministic tool hints (`evaluate_formula` / `compute_metrics`)
   ├── DECISION_RULE    ──► DecisionRulesRegistry lookup
   ├── FRAMEWORK / METH ──► Registry lookup + applicability / prerequisite validation (anti-mechanical)
   ├── BENCHMARK        ──► Strict metadata & comparability completeness check
   ├── CONCEPT / TERM   ──► Exact/alias Registry lookup ──► fallback to HybridKnowledgeRetriever
   └── PRINCIPLE / CASE_STUDY / BEST_PRACTICE ──► HybridKnowledgeRetriever
                                                      ├── DenseChromaRetriever (`marketing_knowledge_v2`)
                                                      ├── BM25OkapiIndex (`k1=1.5, b=0.75`, dual VI/EN)
                                                      └── RRF (`k=60`, `0.5/0.5`) + Dedup + Cap(2/source)
```

---

## 2. Algorithms, Tokenization, Persistence & Configuration

- **Pure-Python BM25Okapi (`src/rag/bm25.py`):** Implements Okapi BM25 ($k_1=1.5, b=0.75$) with `IDF = log(((N - df + 0.5) / (df + 0.5)) + 1.0)`.
- **Dual Tokenization (`DualTokenizer`):** Channel 1 keeps Unicode & Vietnamese diacritics; Channel 2 strips diacritics and maps `đ/Đ → d` without mutating original citation text. Scoring takes `max(exact_score, 0.95 * norm_score)` per token using single-channel `doc_length` and `avgdl` (never doubling scores).
- **Atomic JSON Persistence:** `BM25OkapiIndex.save()` writes to a temp file + `fsync` + `os.replace`, persisting `schema_version`, `index_version`, `created_at`, `updated_at`, `tokenizer_version`, `corpus_fingerprint`, `document_count`, `document_ids`, `document_lengths`, `average_document_length`, `term_frequencies`, `document_frequencies`, and `idf_values`. `load()` validates schema and `corpus_fingerprint` (`BM25IndexCorruptionError`).
- **Dense Adapter (`src/rag/dense_retriever.py`):** Read-only adapter for `marketing_knowledge_v2`; never auto-creates missing collections or touches `brand_knowledge`; distinguishes `dense_distance` from `dense_similarity = 1 / (1 + max(distance, 0))`.
- **Hybrid RRF (`src/rag/hybrid_retriever.py`):** Fuses ranks via $\sum w_r / (k + \text{rank}_r)$ ($k=60$, $w_{\text{dense}}=0.5, w_{\text{bm25}}=0.5$), deduplicates by `chunk_id` and `content_hash`, caps `max_chunks_per_source=2`, blocks `UNVERIFIED`/`LLM_GENERATED` from verified `results`, and handles single/dual backend degradation cleanly.
- **Centralized Config (`src/config.py` + `RetrievalConfiguration`):** All retrieval defaults live in `DEFAULT_PIPELINE_SETTINGS["retrieval"]` and validate non-positive `K`, negative/`NaN`/`Inf` weights, and dual-zero weights.

---

## 3. Files Created & Modified

### Created
- `docs/PHASE_2_MILESTONE_2_IMPLEMENTATION_PLAN.md`
- `src/rag/bm25.py`
- `src/rag/dense_retriever.py`
- `src/rag/hybrid_retriever.py`
- `src/rag/domain_router.py`
- `tests/unit/test_rag_bm25.py`
- `tests/unit/test_rag_dense_retriever.py`
- `tests/unit/test_rag_hybrid_retriever.py`
- `tests/unit/test_rag_specialized_routing.py`
- `tests/unit/test_rag_retrieval_schemas.py`
- `tests/integration/test_rag_hybrid_retrieval.py`

### Modified
- `src/config.py` (added `"retrieval"` config defaults; `rag_v2_enabled=False`)
- `src/rag/schemas.py` (added `RetrievalConfiguration`, `RetrievalRequest`, `BackendStatus`, `RetrievalHit`, `RetrievalTrace`, `RetrievalResponse`)
- `src/rag/__init__.py` (exported M2 symbols)
- `docs/PHASE_2_TEST_STRATEGY.md`, `docs/IMPLEMENTATION_ROADMAP.md`, `CHANGELOG.md`

---

## 4. Test Results (`PASS` / `FAIL` / `BLOCKED` / `SKIPPED`)

| Check | Status | Exact Command & Observed Output |
|---|---|---|
| **Python Compile** | **PASS** | `.\venv\Scripts\python.exe -m compileall -q src app.py main.py` → Exit code `0` |
| **Full Pytest Suite (98 existing + 20 new M2 tests)** | **PASS** | `.\venv\Scripts\python.exe -m pytest -q` → **`118 passed, 27 warnings in 80.20s`** (zero existing assertions weakened) |
| **Legacy ChromaDB Protection** | **PASS** | `get_vector_collection_counts()` → `{'brand_knowledge': 43, 'good_reports': None}` |
| **Citation Builder / Abstention / Lifecycle / 50–100 Q Benchmark** | **SKIPPED** | Explicitly deferred to Milestone 3–4 |
| **Live LLM API / `rank_bm25` / New Embedding Model / Docker** | **SKIPPED** | Prohibited by M2 constraints |
| **Failed / Blocked Checks** | **NONE** | `0` FAIL, `0` BLOCKED |

---

## 5. Isolated Performance Measurements

Measured in an isolated `tempfile.TemporaryDirectory()` (`SimpleHashEmbeddingFunction`, 50 documents, ~450 chars each):
- **Document count:** `50`
- **BM25 build time:** `89.047 ms`
- **BM25 query latency (`top_k=5`):** `5.745 ms`
- **Dense query latency (`top_k=20`, ChromaDB):** `318.421 ms`
- **Hybrid query latency (Dense + BM25 + RRF):** `197.222 ms`
- **BM25 JSON index file size (`bm25_index_v2.json`):** `80,342 bytes` (~`78.5 KB`)
- **Peak traced Python memory (`tracemalloc`):** `7,255.7 KB` (~`7.1 MB`)

---

## 6. Known Limitations & Rollback Strategy

- **Known Limitations:** `SimpleHashEmbeddingFunction` is used in offline/unit tests rather than neural semantic embeddings (`all-MiniLM-L6-v2` is reserved for non-test environments with explicit model selection); `DualTokenizer` provides lexical accent-folding rather than morphological Vietnamese word segmentation.
- **Rollback Strategy:** `RAG_V2_ENABLED` remains `False` in `src/config.py`; production pipeline paths (`CorePipelineService` / `BrandKnowledgeDB`) are unchanged. Disabling or reverting M2 modules requires zero data migration.
- **Stop Gate:** Milestone 2 is complete and **STOPPED** awaiting approval before Milestone 3 (Citations, Abstention & Knowledge Lifecycle).
