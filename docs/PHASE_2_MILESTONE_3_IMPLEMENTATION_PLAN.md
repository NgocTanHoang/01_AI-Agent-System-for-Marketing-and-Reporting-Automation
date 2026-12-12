# Phase 2 — Milestone 3 Implementation Plan: Citations, Abstention & Knowledge Lifecycle

**Document Type:** Design & Audit Specification (Bước A Approved → Bước B Implemented on 2026-12-03; see `docs/PHASE_2_MILESTONE_3_REPORT.md`)  
**Date:** 2026-12-03  
**Platform:** AI Marketing Intelligence Platform (**General Marketing Intelligence Platform**)  
**Prerequisites Verified:** Milestone 0 (`88/88 pytest PASS`), Milestone 1 (`98/98 pytest PASS`), Milestone 2 (`118/118 pytest PASS`, `brand_knowledge` untouched at `43` chunks).

---

## 1. Pre-Implementation Codebase Audit (Verified Facts)

1. **Provenance & Hash Storage (`src/rag/schemas.py`, `src/rag/processing.py`):**
   - `ChunkProvenance` stores all 12 mandatory provenance fields + 12 retrieval fields via `to_chroma_metadata()`.
   - **Audit Gap Found:** `ChunkProvenance.content_hash` currently holds the document-level SHA-256, while `chunk_id` embeds only a 10-char chunk prefix hash. M3.1 will compute/verify a full chunk-level SHA-256 `chunk_content_hash` for strict tamper detection, and keep `page_number=None` unless genuinely present (never fabricated).
2. **Dense & BM25 Index Sync (`src/rag/bm25.py`, `src/rag/dense_retriever.py`, `src/rag/processing.py`):**
   - `BM25OkapiIndex` supports `add_documents`, `remove_documents`, `rebuild`, atomic `save`, and `corpus_fingerprint` integrity checks.
   - `StagedChromaIndexer` supports `upsert_chunks` but does not yet expose `delete_chunks(chunk_ids)` or canonical store synchronization.
   - `DenseChromaRetriever` is read-only on `marketing_knowledge_v2` and protects `brand_knowledge` and `good_reports`.
3. **Quarantine Enforcement (`src/core/knowledge/schemas.py`, `src/rag/hybrid_retriever.py`, `src/rag/domain_router.py`):**
   - `LLM_GENERATED` / `UNVERIFIED_OR_LLM_GENERATED` are blocked from `VERIFIED` status by Pydantic validators and excluded from verified `results` in `HybridKnowledgeRetriever` and `SpecializedKnowledgeRouter`.
   - `VerificationStatus` currently has `verified`, `pending_review`, `unverified`, `deprecated`. M3.3 introduces a dedicated 8-state `LifecycleStatus` mapped cleanly without breaking M1/M2 enums.
4. **Feature Flag `rag_v2_enabled` (`src/config.py:129`):**
   - Set to `False` in `DEFAULT_PIPELINE_SETTINGS["retrieval"]`; RAG v1 (`BrandKnowledgeDB` on `brand_knowledge`) is untouched.
5. **Authentication Audit (`app.py`):**
   - `app.py` currently has no authentication/RBAC layer (planned for Phase 5). Per M3.5 rules, **no unauthenticated public mutating admin endpoints** will be exposed and no fake auth will be invented; lifecycle & sync operations remain cleanly encapsulated in the typed **Service Layer** (with read-only status/citation validation hooks only if appropriate).

---

## 2. Proposed Architecture & Data Model

```text
Canonical Knowledge Store (SQLite: data/knowledge_lifecycle.db; tests: tmp_path)
  ├── knowledge_sources      (source_id, title, metadata_json, active_version, lifecycle_status, is_deleted)
  ├── knowledge_versions     (source_id, version, content_hash, chunks_json, lifecycle_status, created_at, actor, reason)
  ├── knowledge_audit_logs   (operation_id, actor, action, source_id, version, prev_status, new_status, timestamp, reason)
  └── index_sync_records     (sync_id, source_id, version, action, dense_status, bm25_status, overall_status, error_message)
         │
         ▼  [KnowledgeIndexSynchronizer — Outbox / Reconciliation / Rebuild]
   ┌─────────────────────────────────────┬──────────────────────────────────────┐
   ▼                                     ▼                                      │
ChromaDB: `marketing_knowledge_v2`    BM25: `data/chromadb/bm25_index_v2.json`  │
(Derived Dense Index)                 (Derived Sparse Index)                    │
   └─────────────────────────────────────┴──────────────────────────────────────┘
                                         │
                                         ▼
              HybridKnowledgeRetriever + SpecializedKnowledgeRouter
                                         │
                                         ▼
                     CitationBuilder & Validator (M3.1)
                                         │
                                         ▼
                     AbstentionEvaluator (M3.2) ──► GroundedAnswer
```

### Planned New & Modified Files (Bước B)
- **New:** `src/rag/citations.py`, `src/rag/abstention.py`, `src/rag/lifecycle_store.py`, `src/rag/lifecycle.py`, `src/rag/index_sync.py`
- **Modified (Additive):** `src/rag/schemas.py`, `src/rag/__init__.py`
- **Tests (Isolated `tmp_path`):** `tests/unit/test_rag_citations.py`, `tests/unit/test_rag_abstention.py`, `tests/unit/test_rag_lifecycle.py`, `tests/unit/test_rag_index_sync.py`, `tests/integration/test_rag_milestone3_e2e.py`
- **Docs:** `docs/PHASE_2_MILESTONE_3_REPORT.md`, `docs/PHASE_2_TEST_STRATEGY.md`, `docs/TECHNICAL_DESIGN.md`, `docs/MARKETING_KNOWLEDGE_SPECIFICATION.md`, `docs/IMPLEMENTATION_ROADMAP.md`, `CHANGELOG.md`

---

## 3. M3.1 — Evidence-Grounded Citation Contract

- **`CitationRecord` Fields:** `citation_id`, `source_id`, `chunk_id`, `content_hash` (chunk-level SHA-256), `source_title`, `source_type`, `source_uri` (nullable — never fabricated), `page_number` (`int | None = None` — never fabricated), `section_heading` (`str | None`), `source_version`, `verification_status`, `retrieval_method`, `retrieval_rank`, `retrieval_score`, `created_at`, plus `evidence_origin` (`direct_source | secondary_source | background_knowledge | internal_data`).
- **`GroundedAnswer` Contract:** `answer`, `claims` (`list[ClaimRecord]`), `citations` (validated only), `invalid_citations` (rejected with reason codes), `supporting_evidence`, `unsupported_claims`, `assumptions`, `limitations`, `abstention: AbstentionDecision`.
- **Citation Validation & Grounding Rules:**
  1. Referenced chunk must exist in the active/historical canonical store (or validated retrieval store).
  2. Chunk `content_hash` and `source_version` must match the referenced version.
  3. `UNVERIFIED`, `LLM_GENERATED`, `REJECTED`, `DEPRECATED`, `ARCHIVED` sources cannot be promoted into verified citations (no citation laundering).
  4. Claim-evidence term support check: decorative citations attached to unsupported claims are rejected and recorded in `invalid_citations` / trace.
  5. Independent source count deduplicates by unique `source_id` (multiple chunks from one document count as 1 independent source).

---

## 4. M3.2 — Abstention & Evidence Sufficiency Policy

- **7 `AbstentionStatus` States:** `SUFFICIENT_EVIDENCE`, `PARTIAL_EVIDENCE`, `INSUFFICIENT_EVIDENCE`, `CONFLICTING_EVIDENCE`, `UNSUPPORTED_BY_DATA`, `REQUIRES_EXTERNAL_DATA`, `INVALID_EVIDENCE`.
- **`AbstentionDecision`:** `status`, `can_answer: bool`, `reason_codes`, `evidence_count`, `independent_source_count`, `coverage`, `missing_information`, `conflicting_evidence`, `recommended_next_action`.
- **Multi-Signal Policy (No Single Similarity Threshold):**
  - `FORMULA`/`METRIC`: checked via `MetricsRegistry`/`DataAvailabilityStatus` (`UNSUPPORTED` → `UNSUPPORTED_BY_DATA`; `PARTIALLY_SUPPORTED` → `PARTIAL_EVIDENCE` with caveats; `REQUIRES_EXTERNAL_DATA` → `REQUIRES_EXTERNAL_DATA`).
  - `BENCHMARK`: missing `market`, `industry`, `channel`, `period`, or `metric_definition` → rejected (`INVALID_EVIDENCE` / `INSUFFICIENT_EVIDENCE`).
  - Verification & Provenance: `LLM_GENERATED`/`UNVERIFIED` or incomplete provenance → `INVALID_EVIDENCE`.
  - Contradictions: opposing verified evidence (e.g., conflicting numeric/polar conclusions on same entity/metric) → `CONFLICTING_EVIDENCE`, surfacing both sides without arbitrary selection.
  - Partial Answers: when multi-part queries have partial verified coverage, return `PARTIAL_EVIDENCE` (`can_answer=True` for the supported sub-claims + explicit `missing_information`).

---

## 5. M3.3 — Knowledge Lifecycle State Transitions & Audit Trail

- **8 `LifecycleStatus` States:** `DRAFT`, `QUARANTINED`, `PENDING_REVIEW`, `VERIFIED`, `PUBLISHED`, `DEPRECATED`, `ARCHIVED`, `REJECTED`.
- **State Transitions:**
  - Create: standard source → `DRAFT` (or `PENDING_REVIEW`); `LLM_GENERATED` / `UNVERIFIED_OR_LLM_GENERATED` → **forced `QUARANTINED`** (hard block on `VERIFIED`/`PUBLISHED`).
  - `DRAFT` → `PENDING_REVIEW | QUARANTINED | ARCHIVED | REJECTED`
  - `QUARANTINED` → `REJECTED | ARCHIVED` (cannot transition directly to `VERIFIED` or `PUBLISHED`).
  - `PENDING_REVIEW` → `VERIFIED` (requires `actor`, `reason`, complete provenance) | `REJECTED | QUARANTINED | DRAFT`.
  - `VERIFIED` → `PUBLISHED` (requires non-LLM + complete provenance) | `DEPRECATED | ARCHIVED`.
  - `PUBLISHED` → `DEPRECATED | ARCHIVED`.
  - `DEPRECATED` → `ARCHIVED | PUBLISHED` (restore).
  - `ARCHIVED` → `DRAFT` (restore) or rollback to prior version.
  - `REJECTED` → `ARCHIVED`.
- **Status & Versioning (`DEF-01`–`DEF-09` Remediated):** `update_source()` creates an immutable new version (`DRAFT`/`QUARANTINED`) without revoking the live `published_version`'s `PUBLISHED` status in `knowledge_versions`; `restore_version()` restores a prior version (keeping `QUARANTINED` if applicable); `soft_delete_source()` sets `is_deleted=True` + `ARCHIVED` and removes derived index chunks; `restore_source()` recovers non-LLM sources to `DRAFT` and `LLM_GENERATED` sources strictly to `QUARANTINED`. Human verification of quarantined `LLM_GENERATED` content uses `create_human_verified_derivative()` to preserve original provenance immutably and create a new `PENDING_REVIEW` derivative with lineage.
- **Audit Log:** Every operation logs `operation_id`, `actor`, `action`, `source_id`, `version`, `previous_status`, `new_status`, `timestamp`, `reason` (sanitized via `redact_sensitive_text`, zero secrets).

---

## 6. M3.4 — Dense/BM25 Index Synchronization, Recovery & Rollback

- **Honest Cross-Store Design:** SQLite, ChromaDB, and `bm25_index_v2.json` do not share a distributed ACID transaction. Lifecycle state mutations, redacted audit logs, and outbox `index_sync_records` (`PENDING`) are committed atomically inside one SQLite `BEGIN IMMEDIATE` transaction (with `PRAGMA foreign_keys = ON` and `idempotency_key` deduplication); derived ChromaDB `marketing_knowledge_v2` and `BM25OkapiIndex` updates execute post-commit via `KnowledgeIndexSynchronizer` with eventual consistency and controlled reconciliation (`detect_drift()`, `reconcile()`, `rebuild_all()`).
- **Sync Flow:** On `publish`, `deprecate`, `archive`, `soft_delete`, `restore`, or `update` (when new version is published), `KnowledgeIndexSynchronizer` updates ChromaDB `marketing_knowledge_v2` and `BM25OkapiIndex` (atomic JSON save). If either backend fails, the sync record is marked `FAILED` or `DRIFTED` with exact per-backend status.
- **Drift Detection & Recovery:** `detect_drift()` compares expected `PUBLISHED` chunk IDs in SQLite against ChromaDB and BM25 IDs; `reconcile()` repairs drifted/failed entries; `rebuild_all()` cleanly reconstructs both derived indexes from canonical `PUBLISHED` versions.
- **Legacy Protection:** `brand_knowledge` (`43` chunks) and `good_reports` are never written to or modified; `rag_v2_enabled` remains `False`.

---

## 7. Threat Model, Risks & Test Plan

- **Threats Mitigated:** Citation laundering (blocked by `CitationValidator` + origin tagging), LLM/unverified poisoning (forced `QUARANTINED`), stale chunk resurrection after deprecation/deletion (sync removal + canonical filter), split-brain index drift (`detect_drift` + `reconcile` + `rebuild_all`), unauthenticated admin exposure (service-layer only until Phase 5 Auth/RBAC), secret leakage (`redact_sensitive_text`).
- **Test Plan (Bước B, 100% isolated `tmp_path`):** 4 unit suites (`test_rag_citations.py`, `test_rag_abstention.py`, `test_rag_lifecycle.py`, `test_rag_index_sync.py`) + 1 integration suite (`test_rag_milestone3_e2e.py`) + full regression (`pytest`, `compileall`, `eslint`, `vite build`).
- **Acceptance Criteria:** All 14 criteria in Milestone 3 Section 11 verified via automated tests and runtime inspection before final report.
