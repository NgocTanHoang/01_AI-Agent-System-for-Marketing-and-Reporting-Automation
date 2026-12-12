# Phase 2 — Milestone 1 Report: Multi-Format Ingestion & Processing Pipeline

**Report Date:** 2026-12-03  
**Milestone:** Phase 2 — Milestone 1 (Multi-Format Ingestion & Processing Pipeline)  
**Environment:** Local `venv\` (`Python 3.11.9`, `pytest 9.0.3`, `openpyxl 3.1.5`, `python-docx 1.2.0`, `PyYAML 6.0.3`, `pydantic 2.11.10`, `chromadb 1.1.1`), NO new pip packages, NO Docker/Compose, zero live LLM API calls.  
**Data Protection Verified:** Existing `brand_knowledge` ChromaDB collection (`43` chunks) and `good_reports` remain untouched; all unit and integration tests ran in isolated `tmp_path`.

---

## 1. Summary of Implemented Components

| File | Role & Capabilities |
|---|---|
| `src/rag/__init__.py` | Public Milestone 1 exports for `src.rag`. |
| `src/rag/schemas.py` | Pydantic v2 contracts (`IngestionStatus`, `SourceMetadataInput`, `ParsedSection`, `RawDocument`, `NormalizedDocument`, `ChunkProvenance`, `KnowledgeChunk`, `IngestionRecord`, `IndexResult`) preserving all **12 mandatory provenance fields** (`knowledge_id`, `source_id`, `knowledge_type`, `domain`, `category`, `source`, `source_url`, `version`, `reliability_level`, `verification_status`, `created_at`, `updated_at`) and enforcing `LLM_GENERATED` / `UNVERIFIED` quarantine rules. |
| `src/rag/parsers.py` | Format-specific parsers using existing `venv\` libraries: `TxtParser` (`.txt`), `MarkdownParser` (`.md`/`.markdown`, ATX heading stack ignoring `#` inside fenced code blocks), `CsvParser` (`.csv`, delimiter sniffing + header-anchored 15-row groups), `XlsxParser` (`.xlsx`, `openpyxl` `read_only=True, data_only=True` streaming per worksheet with empty-sheet warnings), `DocxParser` (`.docx`, `python-docx` true-order paragraph & table extraction with heading hierarchy), `StructuredYamlParser` (`.yaml`/`.yml`, `KnowledgeItem` schema validation), and `DocumentParserRegistry` (file size, empty-file, encoding, and SHA-256 hash checks). |
| `src/rag/processing.py` | 8-stage deterministic pipeline `KnowledgeIngestionPipeline` (`Source → Extraction → Normalization → Classification → Validation → Chunking → Metadata Enrichment → Indexing`), format-specific chunking strategies, deterministic `source_id` & `chunk_id`, SHA-256 duplicate detection, explicit `FAILED` error recording (`stage_failed`, `error_message`), `InMemoryStagingIndexer`, and `StagedChromaIndexer` (explicitly blocking writes to `brand_knowledge` and `good_reports`). |
| `src/vector_db.py` | Added `name()` and `embed_query()` to `SimpleHashEmbeddingFunction` for full ChromaDB `1.1.1` compatibility in isolated tests. |

### New Test Suites Added (Isolated `tmp_path`)
- `tests/unit/test_rag_parsers.py` (4 test functions covering TXT, MD, CSV, XLSX, DOCX, YAML, size/empty/extension/quarantine errors)
- `tests/unit/test_rag_processing.py` (3 test functions covering 12 provenance fields, deterministic IDs, duplicate skip vs re-index, quarantine, failure recording, atomic YAML items)
- `tests/integration/test_rag_ingestion_pipeline.py` (3 test functions covering legacy collection protection, 6-format + corrupt-file end-to-end ChromaDB staging & manifest recovery, and read-only ingestion of `config/knowledge/*.yaml` into isolated `tmp_path`)

---

## 2. Verification Results (`PASS` / `FAIL` / `BLOCKED` / `SKIPPED`)

| Check | Status | Exact Command & Observed Output |
|---|---|---|
| **Python Syntax / Compile** | **PASS** | `.\venv\Scripts\python.exe -m compileall -q src app.py main.py` → Exit code `0` |
| **Full Pytest Suite (88 existing + 10 M1 tests)** | **PASS** | `.\venv\Scripts\python.exe -m pytest -q` → **`98 passed, 22 warnings in 56.59s`** (zero existing assertions weakened) |
| **Legacy ChromaDB Protection** | **PASS** | `StagedChromaIndexer` raises `ValueError` on `brand_knowledge`/`good_reports`; production `brand_knowledge` remains intact |
| **New Pip Packages / New Venv** | **SKIPPED** | Zero new packages installed; reused existing `venv\` |
| **Live LLM API / Docker / Milestone 2+ RAG** | **SKIPPED** | Explicitly out of scope for Milestone 1 (`ENABLE_MOCK_LLM=true`, no BM25/RRF/retrieval activation yet) |
| **Failed / Blocked Checks** | **NONE** | `0` FAIL, `0` BLOCKED |

---

## 3. Known Notes & Stop Point

- **Empty `benchmarks.yaml` behavior:** `config/knowledge/benchmarks.yaml` intentionally has `items: []` (no fabricated benchmarks in Phase 1/M1), so `StructuredYamlParser` records a clear `FAILED` extraction status (`empty 'items' list`) rather than silently skipping it.
- **Stop Point Reached:** Milestone 1 is complete. Milestone 2 (Pure-Python BM25, Hybrid RRF, and `KnowledgeType`-specialized retrieval) has **not** been started and awaits user approval.
