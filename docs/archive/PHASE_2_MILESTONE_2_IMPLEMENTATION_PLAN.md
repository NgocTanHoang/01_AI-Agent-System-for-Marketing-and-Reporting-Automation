# Phase 2 — Milestone 2 Implementation Plan: Pure-Python BM25, Hybrid RRF & Specialized Retrieval

**Date:** 2026-12-03  
**Milestone:** Phase 2 — Milestone 2 (`M2.1`–`M2.8`)  
**Prerequisites Verified:** Milestone 0 (`88/88 pytest PASS`) and Milestone 1 (`98/98 pytest PASS`, `brand_knowledge` untouched at `43` chunks).

---

## 1. Pre-Implementation Inspection Findings (Verified Against Actual Codebase)

1. **ChromaDB Version & API (`1.1.1`):**
   - `chromadb.PersistentClient` & `get_collection` / `list_collections` work cleanly.
   - Calling `get_or_create_collection` without an explicit `embedding_function` triggers ChromaDB's default ONNX `all-MiniLM-L6-v2` download. Therefore, `DenseChromaRetriever` **must** always accept/pass an explicit `embedding_function` (defaulting to `SimpleHashEmbeddingFunction` in tests/offline mode unless a pre-cached SentenceTransformer function is explicitly supplied).
   - Verified `where` filter syntax in ChromaDB `1.1.1`: supports `{"$and": [{"k": {"$in": ["a", "b"]}}, {"v": {"$ne": "unverified"}}]}` and `$nin`.
2. **Milestone 1 Metadata & Provenance (`src/rag/schemas.py`, `src/rag/processing.py`):**
   - `ChunkProvenance.to_chroma_metadata()` serializes flat primitives (`str`, `int`, `float`, `bool`) with `source_url` normalized to `""` when `None`, and all 12 mandatory provenance fields present.
   - `StagedChromaIndexer` writes `ids=[c.chunk_id]`, `documents=[c.text]`, `metadatas=[c.provenance.to_chroma_metadata()]`.
3. **Actual Taxonomy Enums (`src/core/knowledge/taxonomy.py`):**
   - `VerificationStatus`: `verified`, `pending_review`, `unverified`, `deprecated` (note: `rejected`/`deleted`/`failed` do not exist in `VerificationStatus`, though `IngestionStatus` has `FAILED`; filter logic blocks `unverified`, `deprecated`, plus defensive string exclusions for `rejected`, `deleted`, `failed`).
   - `ReliabilityLevel`: `VERIFIED_AUTHORITATIVE`, `PEER_REVIEWED_OR_ESTABLISHED`, `INDUSTRY_EMPIRICAL`, `INTERNAL_OPERATIONAL`, `UNVERIFIED_DRAFT`, `LLM_GENERATED_UNVERIFIED`.
   - `KnowledgeSourceTier` includes `LLM_GENERATED`; `KnowledgeOriginCategory` includes `UNVERIFIED_OR_LLM_GENERATED`.
   - Zero schema incompatibilities found between M1 and M2.

---

## 2. File Map & Module Dependencies

### New Files
- `src/rag/bm25.py`: `DualTokenizer`, `matches_metadata_filters`, `BM25IndexCorruptionError`, `BM25OkapiIndex` (`k1=1.5, b=0.75`, atomic JSON persistence).
- `src/rag/dense_retriever.py`: `DenseChromaRetriever` (read-only adapter for `marketing_knowledge_v2`).
- `src/rag/hybrid_retriever.py`: `HybridKnowledgeRetriever` (Dense + BM25 + RRF `k=60`, symmetric filtering, dedup, source cap `2`, graceful degradation, trace).
- `src/rag/domain_router.py`: `SpecializedKnowledgeRouter` (11-type routing integrated with `MarketingDomainIntelligenceLayer`).
- `tests/unit/test_rag_bm25.py`
- `tests/unit/test_rag_dense_retriever.py`
- `tests/unit/test_rag_hybrid_retriever.py`
- `tests/unit/test_rag_specialized_routing.py`
- `tests/unit/test_rag_retrieval_schemas.py`
- `tests/integration/test_rag_hybrid_retrieval.py`

### Modified Files (Additive Only)
- `src/config.py`: Add `"retrieval"` block to `DEFAULT_PIPELINE_SETTINGS` (`rag_v2_enabled: False`).
- `src/rag/schemas.py`: Add `RetrievalConfiguration`, `RetrievalRequest`, `BackendStatus`, `RetrievalHit`, `RetrievalTrace`, `RetrievalResponse`.
- `src/rag/__init__.py`: Export M2 public symbols.

### Module Dependency Graph
```text
src/config.py ──▶ src/rag/schemas.py (RetrievalConfiguration.from_settings)
                      │
                      ├──▶ src/rag/bm25.py (DualTokenizer, BM25OkapiIndex, matches_metadata_filters)
                      ├──▶ src/rag/dense_retriever.py (DenseChromaRetriever)
                      │         │
                      └─────────┴──▶ src/rag/hybrid_retriever.py (HybridKnowledgeRetriever)
                                          │
src/core/knowledge/registry.py ───────────┴──▶ src/rag/domain_router.py (SpecializedKnowledgeRouter)
```

---

## 3. Data Flow, Index Format & Contracts

- **Dual Tokenization (Non-Doubling):** Every document produces aligned `(orig_tokens, norm_tokens)` without mutating original citation text. Scoring takes `max(bm25_exact, 0.95 * bm25_normalized)` per query token using single-channel `doc_length` and `avgdl` — preventing term-score doubling and preserving accurate IDF.
- **BM25 Persistence (`bm25_index_v2.json`):** Written atomically via temp file + `fsync` + `os.replace`, containing `schema_version`, `index_version`, `created_at`, `updated_at`, `tokenizer_version`, `corpus_fingerprint`, `document_count`, `document_ids`, `document_lengths`, `average_document_length`, `term_frequencies`, `document_frequencies`, `idf_values`, plus compact normalized tables and document metadata/text map. Validated on `load()` with `BM25IndexCorruptionError`.
- **RRF Fusion:** $\text{RRF}(d) = \sum_{r \in \{\text{dense}, \text{bm25}\}} \frac{w_r}{k + \text{rank}_r(d)}$ with `k=60`, `w_dense=0.5`, `w_bm25=0.5`. Deduplicates by `chunk_id` then `content_hash`, caps at `max_chunks_per_source=2`, and preserves `dense_distance`, `dense_similarity`, `bm25_score`, and `rrf_score` separately.
- **Degradation & Error Handling:** If one backend fails/is unavailable, `HybridKnowledgeRetriever` degrades cleanly (`degraded=True`, `retrieval_method="dense_only"|"bm25_only"`). If both fail, returns structured `RetrievalResponse(degraded=True, error=...)` with zero raw stack traces or secrets.
- **Risks & Rollback:** `RAG_V2_ENABLED` stays `False`; `brand_knowledge` and `good_reports` are never written to; rollback is zero-op (simply do not invoke M2 retrievers).
