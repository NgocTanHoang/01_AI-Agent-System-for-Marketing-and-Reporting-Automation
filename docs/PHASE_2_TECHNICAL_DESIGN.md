# Phase 2 Technical Design — Advanced RAG & Knowledge Lifecycle

**Document Type:** Technical Design Specification (Phase 2 — Pre-Implementation Review)  
**Platform:** AI Marketing Intelligence Platform (General Marketing Intelligence Platform)  
**Baseline Verified:** Phase 1 Closure Audit (`83/83 pytest PASS`, `brand_knowledge` ChromaDB collection with 43 chunks from 9 `.txt` files)  
**Environment Constraints:** Local `venv\` (`Python 3.11.9`), NO Docker/Compose, ZERO new pip packages (`rank_bm25`/`pypdf`/`ragas` NOT installed and NOT required), `HF_HUB_OFFLINE=1` compatible, protect `data/chromadb/brand_knowledge` and `data/raw/`.

---

## 1. Existing Architecture Assessment

### Current State (`src/vector_db.py`)
- **`BrandKnowledgeDB`:** Wraps ChromaDB (`data/chromadb/`) collection `brand_knowledge` (43 indexed chunks from 9 `.txt` files in `data/raw/marketing_content/`), tracked via `data/chromadb/brand_knowledge_manifest.json` (MD5 per filename).
- **Embeddings:** `SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")` (already cached in `%USERPROFILE%\.cache\huggingface\hub`) with `SimpleHashEmbeddingFunction` (128-d deterministic fallback) when offline/unavailable.
- **Chunking:** Double-newline paragraph split with 500-character / 50-overlap sliding window; minimal 6-field metadata (`source_file`, `chunk_index`, `total_chunks`, `channel`, `product_line`, `tone_of_voice`).
- **Report Few-Shot Store:** `ReportHistoryDB` uses separate collection `good_reports` (preserved untouched).

### Reusable Local Dependencies Already in `venv\`
Verified via `importlib.util.find_spec`:
- `chromadb`, `sentence_transformers`, `pydantic`, `PyYAML` (`yaml`), `python-docx` (`docx`), `openpyxl`, `pandas`, stdlib `csv`, `json`, `hashlib`, `re`, `unicodedata`, `sqlite3`.

### Key Gaps Addressed by Phase 2
1. **Dense-only retrieval** misses exact SKUs (`Galaxy S26`, `Find X`), acronyms (`ASP`, `AOV`, `STP`, `ROAS`), campaign IDs, and exact Vietnamese marketing phrases.
2. **Format limitations:** Only `.txt` and `.md` are supported; `CSV`, `XLSX`, `DOCX`, and structured YAML `KnowledgeItem`s cannot be ingested.
3. **Missing 12-field provenance:** Current metadata lacks `knowledge_id`, `source_id`, `knowledge_type`, `domain`, `category`, `source`, `source_url`, `version`, `reliability_level`, `verification_status`, `created_at`, `updated_at`.
4. **No KnowledgeType specialization:** Frameworks, formulas, metrics, decision rules, benchmarks, and unstructured playbooks are treated identically if placed in RAG.
5. **No citation/abstention contract:** Returned text lacks structured `CitationRecord`s and explicit abstention when evidence is absent or below threshold.
6. **No lifecycle management:** No safe Create/Update/Delete/Versioning/Duplicate detection/Consistency check/Failed ingestion recovery.
7. **No retrieval evaluation:** No 50–100 question benchmark measuring Precision@K, Recall@K, MRR, NDCG, Citation Accuracy, Grounding, or Abstention.

---

## 2. Proposed Component Architecture (`src/rag/`)

All new Phase 2 modules reside in `src/rag/` and integrate cleanly with `src/vector_db.py` (preserving `BrandKnowledgeDB` as a backward-compatible adapter) and `src/core/knowledge/` (`MarketingDomainIntelligenceLayer`).

| Module | Responsibility |
|---|---|
| `src/rag/schemas.py` | Pydantic v2 contracts: `RawDocument`, `NormalizedDocument`, `KnowledgeChunk`, `IngestionRecord`, `CitationRecord`, `AbstentionDecision`, `RetrievalHit`, `RetrievalResponse`, `LifecycleReport`, `ConsistencyReport`. |
| `src/rag/parsers.py` | Multi-format parsers (`TxtParser`, `MarkdownParser`, `CsvParser`, `XlsxParser`, `DocxParser`, `StructuredYamlParser`) using only `venv\` libraries, with file-size, encoding, sheet, and row guardrails. |
| `src/rag/processing.py` | Deterministic 8-stage pipeline: `Source → Extraction → Normalization → Classification → Validation → Chunking → Metadata Enrichment → Indexing`. |
| `src/rag/bm25.py` | Pure-Python `BM25OkapiIndex` (`k1=1.5, b=0.75`), Vietnamese/English dual tokenization (exact + diacritic-folded), JSON persistence, incremental add/delete/rebuild. |
| `src/rag/hybrid_retriever.py` | `HybridKnowledgeRetriever`: ChromaDB dense + `BM25OkapiIndex` + Reciprocal Rank Fusion (`RRF`, `k=60`) + metadata filtering + deduplication + reliability/quarantine gating. |
| `src/rag/domain_router.py` | `SpecializedKnowledgeRouter`: Routes queries by `KnowledgeType` & `MarketingDomain`, separating deterministic `FORMULA`/`METRIC`/`DECISION_RULE` execution (`ToolRegistry`) from hybrid retrieval. |
| `src/rag/citations.py` | `CitationBuilder` & `AbstentionEvaluator`: Builds verifiable `CitationRecord`s, enforces evidence vs LLM interpretation separation, triggers explicit abstention when support is insufficient. |
| `src/rag/lifecycle.py` | `KnowledgeLifecycleManager`: Create, Update (version bump + stale chunk purge), Delete, Re-index, SHA-256 Duplicate Detection, Consistency Check, Failed Ingestion Quarantine/Recovery, Migration & Rollback. |
| `src/rag/evaluation.py` | Deterministic offline RAG benchmark runner evaluating `benchmarks/rag/dataset.json` across `Dense-Only`, `BM25-Only`, and `Hybrid RRF`. |

---

## 3. End-to-End Data Flow

### 3.1 Ingestion & Indexing Pipeline
```text
[Source File / Structured YAML]
   │  (TXT, MD, CSV, XLSX, DOCX, YAML)
   ▼
[1. Extraction] ──► Format-specific parser + encoding/size/table guardrails
   │                  (Failure -> Quarantine record in manifest, status=FAILED)
   ▼
[2. Normalization] ──► Unicode NFC, whitespace/newline cleanup, section headers
   ▼
[3. Classification] ──► Assign KnowledgeType, MarketingDomain, category, origin_category
   ▼
[4. Validation] ──► Pydantic BaseKnowledgeItem + LLM_GENERATED quarantine check
   │                 SHA-256 content_hash duplicate / unchanged skip check
   ▼
[5. Chunking] ──► Structure-aware (MD headings / DOCX sections / CSV-XLSX row groups / YAML atomic)
   ▼
[6. Metadata Enrichment] ──► Attach all 12 provenance fields + channel/product/section_path
   ▼
[7. Indexing] ──► Deterministic chunk_id + Atomic Upsert:
                   ├── ChromaDB collection: `marketing_knowledge_v2` (Dense)
                   ├── Pure-Python BM25 JSON: `data/chromadb/bm25_index_v2.json`
                   └── Lifecycle Manifest: `data/chromadb/marketing_knowledge_v2_manifest.json`
```

### 3.2 Query, Specialized Routing, Hybrid Retrieval, Citation & Abstention
```text
[User / Agent Query]
   │
   ▼
[SpecializedKnowledgeRouter] ──► Detect intent, MarketingDomain, candidate KnowledgeTypes
   │
   ├──► Deterministic Path (FORMULA / METRIC / DECISION_RULE):
   │      ├── Lookup FormulaKnowledge / MetricKnowledge / DecisionRuleKnowledge
   │      ├── Check DataAvailabilityStatus (SUPPORTED / PARTIALLY_SUPPORTED / UNSUPPORTED)
   │      └── Execute via ToolRegistry (`compute_metrics`, `evaluate_formula`)
   │          (Never ask Vector RAG to compute KPIs or invent missing formulas)
   │
   └──► Hybrid RAG Path (FRAMEWORK / BENCHMARK / CASE_STUDY / BEST_PRACTICE / Brand Docs):
          ├── Pre-filter: exclude `UNVERIFIED` / `LLM_GENERATED` by default
          ├── Dense Search (ChromaDB `marketing_knowledge_v2`, top_n=20)
          ├── Sparse Search (Pure-Python `BM25OkapiIndex`, top_n=20)
          ├── RRF Fusion (k=60, w_dense=0.5, w_bm25=0.5)
          ├── Exact Dedup (`chunk_id`, `content_hash`) + Source Diversity Cap (max 2/source)
          └── [AbstentionEvaluator]
                ├── Pass ──► Structured `CitationRecord`s -> `verified_observations` / context
                └── Fail ──► `AbstentionDecision(should_abstain=True, reason=...)`
```

---

## 4. Multi-Format Ingestion & 12-Field Provenance Contract

### Supported Parsers (Zero New Dependencies)
| Format | Library | Chunking & Structure Strategy | Guardrails |
|---|---|---|---|
| `.txt` | stdlib | Paragraph (`\n\n`) + sentence-boundary fallback (`chunk_size=500, overlap=50`) | UTF-8/UTF-8-SIG/CP1258 fallback, max 5 MB |
| `.md` | stdlib | Heading-aware (`#`, `##`, `###`) keeping `section_path` per chunk | Preserves code/table blocks intact where <= 800 chars |
| `.csv` | stdlib `csv` | Header-anchored row groups (e.g. 10–15 rows/chunk) repeating column headers | Max 50,000 rows, delimiter sniffing, row-range provenance |
| `.xlsx` | `openpyxl` (`read_only=True`) | Sheet-by-sheet extraction; header-anchored row groups with `sheet_name` + row range | Formula evaluated values (`data_only=True`), skips empty sheets |
| `.docx` | `python-docx` | Heading hierarchy + paragraphs + Markdown-formatted tables | Extracts paragraph styles & table cells cleanly |
| `.yaml` | `PyYAML` + Pydantic | Atomic per `KnowledgeItem` (no mid-record splitting for formulas/rules/metrics) | Strict `BaseKnowledgeItem` / subclass schema validation |

### Mandatory 12 Provenance Fields on Every Chunk
Every `KnowledgeChunk.metadata` (stored in ChromaDB, BM25 metadata, and manifest) **must** preserve:
1. `knowledge_id`
2. `source_id` (`sha256(canonical_source_key)[:16]`)
3. `knowledge_type` (one of the 11 `KnowledgeType` values)
4. `domain` (one of the 20 `MarketingDomain` values)
5. `category`
6. `source`
7. `source_url` (nullable string normalized to `""` in Chroma metadata)
8. `version` (semantic version string, e.g. `"1.0.0"`)
9. `reliability_level` (`ReliabilityLevel`)
10. `verification_status` (`VerificationStatus`)
11. `created_at` (ISO-8601 UTC)
12. `updated_at` (ISO-8601 UTC)

Additional retrieval metadata: `source_tier`, `origin_category`, `chunk_id`, `section_path`, `content_hash` (SHA-256), `language`, `channel`, `product_line`, `chunk_index`, `total_chunks`.

**Deterministic IDs:** `chunk_id = f"{knowledge_id}::v{version}::c{chunk_index}::{sha256(normalized_text)[:10]}"`, guaranteeing idempotent re-indexing with zero duplicates.

**Quarantine Rule:** Items with `source_tier == LLM_GENERATED` or `origin_category == UNVERIFIED_OR_LLM_GENERATED` are rejected if marked `VERIFIED` or authoritative, and are **excluded by default** from verified evidence retrieval (`include_unverified=False`).

---

## 5. Specialized Knowledge Retrieval by `KnowledgeType`

Phase 2 **does not** flatten all 11 knowledge types into interchangeable text chunks:

| KnowledgeType | Primary Retrieval Mechanism | Filtering & Guardrails |
|---|---|---|
| `FORMULA`, `METRIC` | Exact ID / alias lookup in `FormulaRegistry` & `MetricsRegistry` | Executed deterministically via `ToolRegistry` (`compute_metrics`, `evaluate_formula`); `UNSUPPORTED` metrics (`AOV`, `CTR`, `CPC`, verified `ROI`) trigger missing-data caveats. |
| `DECISION_RULE` | Structured prerequisite & condition matching against current metrics | Returns `condition`, `required_evidence`, `interpretation`, `exceptions`; suppressed if `required_evidence` is missing. |
| `FRAMEWORK`, `METHODOLOGY` | Structured registry lookup + Hybrid RAG context | **Anti-mechanical rule:** checks `applicability`, `prerequisites`, and `DataAvailabilityStatus`; omitted with rationale if dataset cannot support it. |
| `BENCHMARK` | Strict metadata-filtered retrieval (`industry`, `market`, `channel`, `period`) | Rejects unsourced benchmarks; always attaches `comparability_limitations` and `period`. |
| `CONCEPT`, `PRINCIPLE`, `TERMINOLOGY` | Exact term/alias lookup first, Hybrid RRF fallback | Preserves `distinguished_from` (e.g., `ASP` vs `AOV`, `Budget` vs `Actual Spend`). |
| `CASE_STUDY`, `BEST_PRACTICE`, Brand Docs | Section-aware chunked Hybrid RAG (Dense + BM25 + RRF) | Returns cited snippets with `section_path`, `source`, and `verification_status`. |

---

## 6. Hybrid Retrieval, Filtering, Deduplication & Reranking Policy

- **Pure-Python `BM25OkapiIndex`:** Implements standard Okapi BM25 ($k_1 = 1.5, b = 0.75$) in pure Python. Uses **dual tokenization**: original lowercased Unicode tokens (`\w+`) plus ASCII/diacritic-folded tokens (preserving Vietnamese `đ/Đ → d`) so accented and unaccented queries both match accurately.
- **ChromaDB Dense Retrieval:** Queries `marketing_knowledge_v2` using cached `all-MiniLM-L6-v2` (or `SimpleHashEmbeddingFunction` in tests/offline fallback).
- **Reciprocal Rank Fusion (RRF):**
  $$\text{RRF}(d) = \frac{w_{\text{dense}}}{k + r_{\text{dense}}(d)} + \frac{w_{\text{bm25}}}{k + r_{\text{bm25}}(d)}, \quad k = 60,\; w_{\text{dense}} = 0.5,\; w_{\text{bm25}} = 0.5$$
  Deterministic tie-breaking: `(rrf_score DESC, dense_score DESC, bm25_score DESC, chunk_id ASC)`.
- **Metadata Filtering:** Applied symmetrically to both ChromaDB `where` filters and the `BM25OkapiIndex` candidate pool **before** RRF fusion (`knowledge_type`, `domain`, `reliability_level`, `verification_status`, `channel`, `product_line`, `exclude_unverified=True`).
- **Deduplication:** Exact `chunk_id` and `content_hash` deduplication + per-`source_id` diversity cap (default `max_chunks_per_source=2`).
- **Reranker Policy:** **No cross-encoder model download** in Phase 2 baseline. Provide a clean `BaseReranker` interface hook; only evaluate an optional reranker if Milestone 4 benchmark results show a measurable precision/MRR bottleneck within local CPU/disk limits.

---

## 7. Citation, Evidence Grounding & Abstention

- **`CitationRecord` Schema:** `citation_id`, `source_id`, `source_document`, `knowledge_id`, `knowledge_type`, `chunk_id`, `section_path`, `excerpt`, `source_url`, `verification_status`, `reliability_level`, `retrieval_score`.
- **Evidence vs. Interpretation Boundary:** Retrieved chunks and deterministic metric values populate `verified_observations` / `citations`; LLM reasoning populates `framework_interpretation` and `recommendations`; gaps populate `missing_information`.
- **`AbstentionEvaluator` Triggers:** Returns `AbstentionDecision(should_abstain=True, reason=..., missing_requirements=[...])` when:
  1. Zero chunks survive metadata + verification filters.
  2. Both dense similarity and BM25 relevance fall below calibrated minimum thresholds (no lexical or semantic grounding).
  3. The query targets an `UNSUPPORTED` or `REQUIRES_EXTERNAL_DATA` metric/benchmark with no verified external source indexed.

---

## 8. Knowledge Lifecycle, Migration & Rollback Strategy

### Lifecycle Operations (`KnowledgeLifecycleManager`)
- **`ingest_source` / `create`:** Parse, validate, deduplicate by SHA-256 `content_hash`, index to ChromaDB + BM25, record `ACTIVE` in manifest.
- **`update_source`:** Detect changed `content_hash`, increment semantic `version`, delete old `chunk_ids` from ChromaDB & BM25, upsert new chunks, mark prior revision `SUPERSEDED`.
- **`delete_source`:** Remove all associated `chunk_ids` from ChromaDB & BM25, mark `DELETED` in manifest (soft audit trail retained).
- **`reindex_source` / `reindex_all`:** Rebuild chunks deterministically without duplicating IDs.
- **`detect_duplicates`:** Report exact `content_hash` collisions and near-duplicate normalized texts across sources.
- **`check_consistency`:** Cross-check `marketing_knowledge_v2` ChromaDB IDs, `bm25_index_v2.json` doc IDs, and manifest `ACTIVE` chunk IDs; report orphans or missing vectors and support automated repair.
- **`recover_failed_ingestions`:** Persist `FAILED` records with stage + error message in manifest without corrupting `ACTIVE` chunks; allow retry after fixing source file.

### Zero-Data-Loss Migration & Rollback
1. **Preserve Legacy Collection:** Existing `brand_knowledge` (43 chunks) and `good_reports` in `data/chromadb/` are **never modified or dropped** during Phase 2 rollout.
2. **Side-by-Side V2 Store:** New collection `marketing_knowledge_v2` + `data/chromadb/bm25_index_v2.json` + `data/chromadb/marketing_knowledge_v2_manifest.json`.
3. **Seed Migration:** Ingest the 9 existing `.txt` files from `data/raw/marketing_content/` plus verified `config/knowledge/*.yaml` seeds into `marketing_knowledge_v2` with explicit provenance (`INTERNAL_BRAND_DOCUMENT` / `INTERNAL_SYNTHETIC_DATASET`).
4. **Feature Flag & Safe Fallback:** Controlled via `RAG_V2_ENABLED` (default `false` until Milestone 4 passes). If `marketing_knowledge_v2` is empty or unavailable, `HybridKnowledgeRetriever` falls back cleanly to `BrandKnowledgeDB`.
5. **Instant Rollback:** Set `RAG_V2_ENABLED=false` (and optionally delete only `marketing_knowledge_v2` + v2 JSON files); legacy `brand_knowledge` remains 100% intact.

---

## 9. Resource Footprint, Milestones & Acceptance Criteria

### Resource Estimates
- **New pip installs:** 0
- **New model downloads:** 0 MB (reuses cached `all-MiniLM-L6-v2` + `HF_HUB_OFFLINE=1` + `SimpleHashEmbeddingFunction` in tests)
- **Additional disk usage:** < 15 MB (BM25 JSON, lifecycle manifest, 50–100 Q benchmark dataset & reports)

### Incremental Milestones
- **Milestone 0 (Phase 1.5 Integration Closure):** Close the 2 unintegrated + 3 partial Phase 1 items (`ToolRegistry`, `MarketingDomainIntelligenceLayer`, `PromptRegistry`, `structured_data` persistence, metric label consistency).
- **Milestone 1 (Ingestion & Processing):** `src/rag/schemas.py`, `parsers.py`, `processing.py` + parser/provenance unit tests.
- **Milestone 2 (Pure-Python BM25, Hybrid RRF & Specialized Routing):** `bm25.py`, `hybrid_retriever.py`, `domain_router.py` + unit tests.
- **Milestone 3 (Citations, Abstention & Lifecycle):** `citations.py`, `lifecycle.py`, migration preserving `brand_knowledge` + lifecycle/recovery tests.
- **Milestone 4 (50–100 Q Benchmark & Evaluation):** `benchmarks/rag/dataset.json`, `src/rag/evaluation.py`, comparative `Dense-Only` vs `BM25-Only` vs `Hybrid RRF` run.
- **Milestone 5 (Runtime Wiring, Optional Additive API & Full Regression):** Wire `SpecializedKnowledgeRouter` / `HybridKnowledgeRetriever` behind `RAG_V2_ENABLED`, optional additive `/api/knowledge/*` endpoints, full `pytest` + `eslint` + `vite build` + local Mock E2E.

### Acceptance Criteria (Phase 2)
1. Ingestion supports `TXT`, `MD`, `CSV`, `XLSX`, `DOCX`, and structured `YAML` using only existing `venv\` libraries.
2. Every indexed chunk preserves all 12 required provenance fields and deterministic `chunk_id`.
3. `LLM_GENERATED` / `UNVERIFIED` items cannot enter verified retrieval results.
4. `FORMULA` / `METRIC` / `DECISION_RULE` queries route deterministically to registries/`ToolRegistry` rather than free-text vector guessing.
5. Hybrid retrieval executes ChromaDB Dense + Pure-Python BM25 + RRF (`k=60`) + metadata filtering + deduplication deterministically.
6. Every grounded answer attaches `CitationRecord`s; unanswerable/low-evidence/`UNSUPPORTED` queries trigger explicit `AbstentionDecision`.
7. Lifecycle CRUD (`create`, `update`, `delete`, `reindex`, `detect_duplicates`, `check_consistency`, `recover_failed_ingestions`) passes isolated tests.
8. Legacy `brand_knowledge` (43 chunks) remains intact with one-flag rollback (`RAG_V2_ENABLED=false`).
9. Offline 50–100 Q benchmark runs deterministically across `Dense-Only`, `BM25-Only`, and `Hybrid RRF` and emits all 9 required metrics without fabricated numbers.
10. Zero regressions across all 83+ existing `pytest` tests, `eslint`, `vite build`, and Mock Mode E2E.
