# Phase 2 Test Strategy & RAG Evaluation Specification

**Document Type:** Test Strategy & Offline Benchmark Specification (Phase 2)  
**Environment:** Local `venv\` (`Python 3.11.9`, `pytest 9.0.3`), `ENABLE_MOCK_LLM=true`, `DDGS_ENABLED=false`, `HF_HUB_OFFLINE=1`, NO Docker/Compose.  
**Data Protection Rule:** All automated tests must operate in isolated `tmp_path` directories using `SimpleHashEmbeddingFunction` and **never** mutate `data/chromadb/brand_knowledge`, `data/raw/`, or `.env`.

---

## 1. Test Pyramid & Scope

### 1.1 Milestone 0 (Phase 1.5 Integration Closure) Verification
Before Phase 2 RAG tests begin, add/run integration checks verifying:
- `ToolRegistry.execute(...)` is invoked at runtime by `CorePipelineService` / `MarketingRouterAgent` for deterministic metric/formula, SQL, vector, and search calls, enforcing timeouts and permissions.
- `MarketingDomainIntelligenceLayer` is queried at runtime to supply `DataAvailabilityStatus`, applicable `DecisionRuleKnowledge`, and candidate `FrameworkKnowledge`.
- `MarketingRouterAgent`, `CorePipelineService._relax_query()`, and `build_document_artifact()` load templates from `PromptRegistry` (`config/prompts/router.yaml`, `config/prompts/agents.yaml`).
- `AgentStatus` persists optional `structured_data`, `prompt_version`, `attempts`, and `error_type` without breaking existing dashboard/API consumers.
- Metric labels (`Lợi nhuận (Proxy)`, `ROI (Proxy)`, `ROAS (Proxy)`, `ASP`) and definitions are consistent across `src/core/metrics.py`, `dashboard_builder.py`, `reporting.py`, `analyst_fallback.py`, and `config/knowledge/metrics.yaml`.

### 1.2 Phase 2 Unit Test Suites (`tests/unit/`)
*(M1, M2 & M3 suites implemented and verified in `128 passed` suite as of 2026-12-03; M4 benchmark suite pending.)*
| Test File | Key Scenarios Verified |
|---|---|
| `test_rag_parsers.py` | Valid parsing for `TXT`, `MD`, `CSV`, `XLSX`, `DOCX`, `YAML`; empty files; UTF-8/CP1258 encoding; oversized file rejection; malformed spreadsheet/XML error handling. |
| `test_rag_processing.py` | Full 12-field provenance preservation; deterministic `source_id` & `chunk_id`; heading/row-group chunk boundaries; `LLM_GENERATED` / `UNVERIFIED` quarantine rejection; SHA-256 duplicate detection. |
| `test_rag_bm25_hybrid.py` | Pure-Python `BM25OkapiIndex` TF/IDF scoring; Vietnamese diacritic-aware dual tokenization; ChromaDB dense + BM25 RRF (`k=60`) fusion; pre-RRF metadata filtering; exact dedup + per-source cap; deterministic tie-breaking. |
| `test_rag_specialized_routing.py` | `KnowledgeType`-aware routing (`FORMULA`/`METRIC`/`DECISION_RULE` → deterministic `ToolRegistry`/registry lookup; `FRAMEWORK` anti-mechanical omission when prerequisites fail; unsourced `BENCHMARK` rejection; `CASE_STUDY`/`BEST_PRACTICE` → Hybrid RAG). |
| `test_rag_citations_abstention.py` | `CitationRecord` completeness (`source_id`, `chunk_id`, `section_path`, `verification_status`); evidence vs interpretation separation; `AbstentionEvaluator` firing on 0-hit filter, below-threshold scores, and `UNSUPPORTED` metrics. |
| `test_rag_lifecycle.py` | `create`, `update` (version bump + stale chunk removal), `delete` (Chroma + BM25 removal), `reindex_all` idempotency, `check_consistency` orphan/missing detection & repair, `recover_failed_ingestions`, side-by-side migration preserving `brand_knowledge`, and `RAG_V2_ENABLED=false` rollback. |

### 1.3 Integration & Regression Suites
- `tests/integration/test_rag_end_to_end.py`: Multi-format fixture ingestion (`TXT`/`MD`/`CSV`/`XLSX`/`DOCX`) → `HybridKnowledgeRetriever` → `SpecializedKnowledgeRouter` → `CorePipelineService` (Mock Mode) verifying citations, abstention, and backward compatibility with `RAG_V2_ENABLED` toggled `false`/`true`.
- **Full Regression Gate:** Every existing test (currently `83 passed`), `compileall`, `frontend` `eslint` (0 errors), `vite build`, and local Mock Mode E2E verification must pass without relaxing assertions.

---

## 2. 50–100 Question RAG Evaluation Benchmark (`benchmarks/rag/`)

### 2.1 Dataset Specification (`benchmarks/rag/dataset.json`)
- **Target Size:** **65–80 curated questions** (strictly within the 50–100 range), version-controlled and reproducible offline without live LLM calls.
- **Stratified Composition:**

| Category | Target Count | Purpose |
|---|---:|---|
| Brand & Campaign Unstructured Prose | 15–18 | Exact SKU/channel/tone-of-voice + semantic paraphrase retrieval over brand guidelines |
| Concepts, Terminology & Principles | 10–12 | Definitions & distinctions (`ASP` vs `AOV`, `Budget` vs `Actual Spend`, `STP`) |
| Frameworks & Methodologies | 10–12 | Applicable vs inapplicable framework selection (`SWOT`, `STP`, `PESTEL` missing external data) |
| Formulas & Metrics | 10–12 | Deterministic routing (`compute_metrics` / `evaluate_formula`) vs `UNSUPPORTED` caveats |
| Decision Rules & Benchmarks | 8–10 | Prerequisite checks, comparability limitations, unsourced benchmark rejection |
| Unanswerable / Abstention Cases | 12–16 | ~20% negative controls: missing `clicks`/`impressions`/`COGS`/`order_id`, out-of-scope topics |

- **Language & Lexical Coverage:** Mix of Vietnamese and English queries, exact keyword queries (campaign names, SKUs, acronyms), and semantic paraphrases.

### 2.2 Benchmark Item JSON Schema
```json
{
  "query_id": "rag_q001",
  "query": "string",
  "language": "vi | en",
  "expected_domain": "MarketingDomain",
  "expected_knowledge_types": ["KnowledgeType"],
  "expected_route": "deterministic_tool | hybrid_rag | abstain",
  "expected_source_ids": ["source_id_or_knowledge_id"],
  "expected_chunk_ids": ["optional_exact_chunk_id"],
  "required_evidence_terms": ["key_fact_1"],
  "should_abstain": false,
  "rationale": "Why this ground-truth expectation holds"
}
```

### 2.3 Evaluation Metrics (`src/rag/evaluation.py`)
All 9 required metrics are computed deterministically from retrieval & routing outputs (no fabricated baseline numbers; actual numbers will be generated into `benchmarks/rag/baseline_report.json` during Milestone 4):

1. **`Precision@K` (`K=3, 5`):** Fraction of top-$K$ retrieved hits belonging to `expected_source_ids` / `expected_chunk_ids`.
2. **`Recall@K` (`K=3, 5`):** Fraction of expected ground-truth items appearing in top-$K$ hits.
3. **`MRR` (Mean Reciprocal Rank):** Mean of $1 / \text{rank}_1$ for the first relevant hit across answerable queries.
4. **`NDCG@K` (`K=5`):** Normalized Discounted Cumulative Gain using graded relevance (`2` = exact `chunk_id` or `knowledge_id` match, `1` = same `source_id`, `0` = irrelevant).
5. **`Citation Accuracy`:** Fraction of returned `CitationRecord`s whose `source_id`, `chunk_id`, `excerpt`, and `verification_status` resolve to an active, non-quarantined chunk matching expected evidence.
6. **`Evidence Grounding`:** Fraction of `required_evidence_terms` present in the returned cited evidence (for answerable queries), plus zero unverified/quarantined leakage.
7. **`Abstention Correctness`:** Abstention Precision, Recall, F1, and overall accuracy comparing predicted `should_abstain` against ground-truth `should_abstain`.
8. **`Knowledge-Type Selection Accuracy`:** Fraction of queries where `SpecializedKnowledgeRouter` selects the expected primary `KnowledgeType` / execution path (`deterministic_tool` vs `hybrid_rag` vs `abstain`).
9. **`Domain Relevance`:** Fraction of top-$K$ hits (and routed domain) matching `expected_domain`.

### 2.4 Comparative Baseline Protocol (No Fabricated Targets)
In Milestone 4, `src/rag/evaluation.py` will run the identical `benchmarks/rag/dataset.json` across three retrieval configurations:
1. **`Dense-Only`** (ChromaDB vector similarity only)
2. **`BM25-Only`** (Pure-Python `BM25OkapiIndex` only)
3. **`Hybrid RRF`** (Dense + BM25 + RRF `k=60` + `SpecializedKnowledgeRouter`)

Regression floors in `tests/` will be locked **after** observing real Milestone 4 measurements, verifying empirically that `Hybrid RRF` improves or matches single-mode baselines on lexical + semantic queries while maintaining abstention safety.
