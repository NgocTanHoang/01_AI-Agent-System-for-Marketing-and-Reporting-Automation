# PHASE 2 — MILESTONE 3 REMEDIATION PLAN

**Document Type:** Root-Cause Analysis & Approved Remediation Plan (`DEF-01` – `DEF-09`)  
**Date:** 2026-12-03  
**Reference Audit:** `docs/PHASE_2_MILESTONE_3_CLOSURE_AUDIT.md` (`NOT_APPROVED`)  
**Platform:** AI Marketing Intelligence Platform (*General Marketing Intelligence Platform*)  
**Scope Policy:** Controlled remediation only (`src/rag/`, `src/core/utils/`, `tests/`, additive SQLite migrations, `docs/`, `CHANGELOG.md`). No architecture rewrite, no Milestone 4, `rag_v2_enabled` remains `False`, no public admin endpoints, no RAG v1/legacy data mutation.

---

## 1. Baseline & Invariants

- **Protected Data:** `data/raw/marketing_intelligence.db`, `data/memory.db`, `data/chromadb/` (`brand_knowledge = 43`, `good_reports = None`), `.env`, and `rag_v2_enabled = False` remain untouched. `data/knowledge_lifecycle.db` does not exist in production (`False`); all automated tests run in isolated `tmp_path` fixtures.
- **Core Architectural Invariants:**
  1. **Lifecycle & Versioning (`DEF-01`):** Separate source working state (`active_version`, `lifecycle_status`) from version-level state (`knowledge_versions.lifecycle_status`) and serving pointer (`published_version`). Creating a draft `v1.1.0` never revokes `v1.0.0` `PUBLISHED` retrieval; only a successful `publish_source()` advances `published_version`.
  2. **Transactional Outbox (`DEF-03`):** Lifecycle mutation, redacted audit log, and outbox `PENDING` record execute inside one `BEGIN IMMEDIATE` SQLite transaction. Derived Dense (ChromaDB) and BM25 updates run after commit with idempotency and recovery (`reconcile()`, `rebuild_all()`).
  3. **Security & Redaction (`DEF-02`):** Centralized `redact_sensitive_text()` sanitizes Bearer/Basic headers, provider prefixes (`nvapi-`, `gsk_`, `sk-or-`, `sk-`, `sk-proj-`), and key-value credentials (`password`, `passwd`, `api_key`, `apikey`, `secret`, `access_token`, `refresh_token`, `token`) before any SQLite or log write, preserving non-sensitive context.
  4. **Foreign Key Enforcement (`DEF-04`):** `PRAGMA foreign_keys = ON` is enforced and verified (`== 1`) on every SQLite connection. No `ON DELETE CASCADE` or destructive table drops.
  5. **Metric Availability & Temporal/Scope Conflict (`DEF-05`):** Metric definitions continue to come from `MarketingDomainIntelligenceLayer` / `config/knowledge/metrics.yaml`. CPA, CAC, true profit, AOV, CTR, CPC, and unattributed ROAS are checked accurately; `_detect_conflicts()` distinguishes disjoint periods, markets, channels, and metric definitions.
  6. **4-Layer Citation Grounding (`DEF-06`):** Separate structural validation, evidence integrity validation, deterministic contradiction checks (negation, polarity, numeric, time-period, entity), and deterministic grounding confidence. Unknown/empty `source_id` or empty `retrieval_method` are rejected; unverifiable claims remain unsupported/unverified.
  7. **Quarantine Invariant & Immutable Provenance (`DEF-07`):** Original `LLM_GENERATED` provenance is immutable and never directly transitioned to `DRAFT`/`PENDING_REVIEW`/`VERIFIED`/`PUBLISHED` via `archive`, `restore_source`, or `restore_version`. Human verification creates a new derivative source in `PENDING_REVIEW` with explicit `actor`, `reason`, `evidence_ref`, and lineage pointers (`derived_from_source_id`, `derived_from_version`, `human_review_evidence_ref`).
  8. **Per-Claim Evidence Selection (`DEF-08`):** `KnowledgeRAGService.query_grounded()` matches evidence per claim rather than defaulting to `supporting_evidence[0]`; RAG v2 remains decoupled from `CorePipelineService`/`app.py` behind `rag_v2_enabled=False`.
  9. **Duplicate Policy & Concurrency (`DEF-09`):** Enforce unique `chunk_id` per version, configurable duplicate-chunk policy, intentional metadata-only revision & `restore_version()` support, `idempotency_key` deduplication, and `BEGIN IMMEDIATE` serialization to prevent lost updates.

---

## 2. Staged Execution Order

1. **Stage 1 — `DEF-01` & `DEF-03`:** Lifecycle versioning separation, atomic SQLite transaction + outbox `PENDING`, `DriftReport` draft/change clarity, and `filter_authorized_hits()` version-level authorization.
2. **Stage 2 — `DEF-02` & `DEF-04`:** Centralized `src/core/utils/redaction.py` + `PRAGMA foreign_keys = ON` on all connections + safe additive schema checks.
3. **Stage 3 — `DEF-05` & `DEF-06`:** Registry-driven `AbstentionEvaluator` + temporal/scope conflict disambiguation; 4-layer `CitationValidator` with deterministic negation/contradiction/mismatch checks.
4. **Stage 4 — `DEF-07`:** Provenance-based quarantine enforcement across all lifecycle methods + `create_human_verified_derivative()` with immutable original provenance and lineage.
5. **Stage 5 — `DEF-08` & `DEF-09`:** Per-claim evidence selection in `KnowledgeRAGService`; duplicate chunk/content policy, `idempotency_key`, and `BEGIN IMMEDIATE` concurrency safety.
6. **Stage 6 — Integration, Verification Gates & Deliverables:** Full chain integration tests, failure injection & recovery, all 9 adversarial probes, `compileall`, full `pytest`, frontend `eslint` + `vite build`, data integrity comparison, and final reports.
