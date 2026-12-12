# Marketing Knowledge Specification — AI Marketing Intelligence Platform

**Document Type:** Domain Intelligence & Knowledge Architecture Specification  
**Target Package:** `src/core/knowledge/` & `config/knowledge/`  
**Alignment:** Extends `IMPLEMENTATION_ROADMAP.md`, `TECHNICAL_DESIGN.md`, and `TEST_STRATEGY.md`.

---

## 1. Purpose & Core Principles

To evolve from generic LLM responses into an **evidence-grounded Marketing Decision Support System**, the platform separates **unstructured brand/market documents** (ChromaDB + BM25) from **structured Marketing Domain Intelligence** (validated schemas for frameworks, formulas, methodologies, decision rules, benchmarks, and case studies).

### Guiding Principles
1. **Typed Knowledge Contracts:** Each knowledge type has a dedicated Pydantic v2 schema instead of forcing formulas, decision rules, or benchmarks into generic prose.
2. **Strict Provenance & Verification:** Every item records its source tier, attribution, and verification state. Never fabricate sources, URLs, or claim unverified knowledge is verified.
3. **LLM-Generated Quarantine:** LLM-generated content is never treated as verified domain knowledge by default.
4. **Anti-Mechanical Application:** Agents must NOT apply frameworks (e.g., SWOT, STP) mechanically to simple lookups or retrieve unrelated knowledge just to pad output.
5. **Deterministic Grounding:** Quantitative metrics (`ROAS`, `ROI`, `CPA`, `AOV`, `conversion_rate`) must be computed deterministically by `MetricsTool` using `FormulaKnowledge` definitions, not guessed by an LLM.

---

## 2. Comprehensive Marketing Knowledge Taxonomy & 7 Logical Modules

The `Marketing Domain Intelligence Layer` (`src/core/knowledge/`) is organized into **7 logical modules**:
1. `marketing_knowledge` — terminology, concepts, principles, definitions.
2. `framework_registry` — structured frameworks (STP, 4P, 7P, SWOT, PESTEL, Porter's Five Forces, JTBD, Customer Journey, Persona, AIDA, AISAS, Marketing Funnel, BCG Matrix, Ansoff Matrix, Brand Positioning).
3. `formula_registry` — deterministic formulas, grain, time window, attribution basis, zero-denominator & missing-data behavior.
4. `metrics_registry` — metric definitions, units, data sources, caveats, and `DataAvailabilityStatus` (`SUPPORTED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`, `REQUIRES_EXTERNAL_DATA`).
5. `decision_rules` — conditional, contextual, evidence-bound interpretation & action rules.
6. `benchmark_registry` — sourced industry, market, channel, and time-specific benchmarks (never fabricated).
7. `domain_evaluation` — evaluation of marketing reasoning, formula/framework selection, and hallucination detection (Phase 4).

### 10 Top-Level Domains ↔ 20 Granular Sub-Domains (`MarketingDomain`)
1. **Marketing Strategy & Planning** → `marketing_fundamentals`, `marketing_strategy_planning`
2. **Market & Competitor Intelligence** → `market_research_intelligence`, `competitive_intelligence`, `marketing_research_methodology`
3. **Customer & Consumer Intelligence** → `consumer_behavior`, `segmentation_targeting_positioning`, `customer_experience_journey`
4. **Brand Intelligence** → `brand_management`
5. **Product & Pricing Intelligence** → `product_management`, `pricing_strategy`
6. **Marketing Campaign Intelligence** → `integrated_marketing_communications`, `advertising_promotion`
7. **Digital & Channel Intelligence** → `channel_distribution`, `digital_social_marketing`
8. **Content & Communication Intelligence** → `content_marketing`
9. **Sales & Customer Lifecycle Intelligence** → `crm`, `sales_customer_lifecycle`
10. **Marketing Measurement & Analytics** → `marketing_analytics_measurement`, `case_studies_best_practices`

Defined via `MarketingDomain(str, Enum)`. Not all 20 sub-domains are populated in Phase 1; they establish the canonical taxonomy across Phases 1–5.

| # | Enum Value (`MarketingDomain`) | Domain Name | Priority Tier |
|---:|---|---|---|
| 1 | `marketing_fundamentals` | Marketing Fundamentals & Principles | Tier 1 (Phase 1–2) |
| 2 | `marketing_strategy_planning` | Marketing Strategy & Planning | Tier 1 (Phase 1–2) |
| 3 | `market_research_intelligence` | Market Research & Market Intelligence | Tier 1 (Phase 1–2) |
| 4 | `consumer_behavior` | Consumer Behavior & Customer Psychology | Tier 2 (Phase 2–3) |
| 5 | `segmentation_targeting_positioning` | Segmentation, Targeting & Positioning (STP) | Tier 1 (Phase 1–2) |
| 6 | `brand_management` | Brand Management & Brand Strategy | Tier 1 (Phase 1–2) |
| 7 | `product_management` | Product Management & Product Strategy | Tier 1 (Phase 1–2) |
| 8 | `pricing_strategy` | Pricing Strategy | Tier 2 (Phase 2–3) |
| 9 | `channel_distribution` | Channel Management & Distribution | Tier 1 (Phase 1–2) |
| 10 | `integrated_marketing_communications` | Integrated Marketing Communications (IMC) | Tier 2 (Phase 2–3) |
| 11 | `advertising_promotion` | Advertising & Promotion | Tier 2 (Phase 2–3) |
| 12 | `digital_social_marketing` | Digital Marketing & Social Media | Tier 1 (Phase 1–2) |
| 13 | `content_marketing` | Content Marketing & Communication | Tier 1 (Phase 1–2) |
| 14 | `crm` | Customer Relationship Management (CRM) | Tier 2 (Phase 2–3) |
| 15 | `customer_experience_journey` | Customer Experience & Customer Journey | Tier 2 (Phase 2–3) |
| 16 | `sales_customer_lifecycle` | Sales & Customer Lifecycle | Tier 2 (Phase 2–3) |
| 17 | `marketing_analytics_measurement` | Marketing Analytics & Measurement | Tier 1 (Phase 1–2) |
| 18 | `marketing_research_methodology` | Marketing Research Methodology | Tier 2 (Phase 2–3) |
| 19 | `competitive_intelligence` | Competitive Intelligence | Tier 1 (Phase 1–2) |
| 20 | `case_studies_best_practices` | Marketing Case Studies & Best Practices | Tier 3 (Phase 3–4) |

---

## 3. Knowledge Type Classification (`KnowledgeType`)

Each knowledge item must declare one of 11 explicit types:

- `CONCEPT` — Core theoretical idea (e.g., *Marketing Mix*, *Customer Equity*).
- `PRINCIPLE` — Foundational rule or empirical regularity (e.g., *Double Jeopardy Law*, *Evidence-First Attribution*).
- `TERMINOLOGY` — Canonical term definition & disambiguation (e.g., *ROAS vs ROI*).
- `FRAMEWORK` — Structured multi-step analytical model (e.g., *SWOT*, *STP*, *AARRR Funnel*).
- `METHODOLOGY` — Systematic research/experimental design (e.g., *A/B Holdout Testing*, *Conjoint Analysis*).
- `FORMULA` — Mathematical definition with grain, denominator rules, and missing-data behavior.
- `METRIC` — KPI definition, unit, interpretation direction, and schema mapping.
- `DECISION_RULE` — Conditional `IF condition + evidence THEN action` rule with exceptions.
- `BENCHMARK` — Reference performance range scoped by industry, market, channel, segment, and period.
- `CASE_STUDY` — Documented real-world campaign/strategy with context, execution, and verified outcomes.
- `BEST_PRACTICE` — Actionable tactical guideline scoped to channel/format.

---

## 4. Common Knowledge Metadata (`BaseKnowledgeItem`)

All 11 knowledge types inherit from `BaseKnowledgeItem` (Pydantic v2) with **18 required common metadata fields** plus provenance governance fields:

| Field | Type | Description / Validation Rule |
|---|---|---|
| `knowledge_id` | `str` | Unique canonical slug (e.g., `formula.roas.v1`) |
| `name` | `str` | Human-readable title |
| `knowledge_type` | `KnowledgeType` | One of the 11 enum values |
| `domain` | `MarketingDomain` | One of the 20 taxonomy domains |
| `category` | `str` | Sub-category within the domain |
| `description` | `str` | Concise summary of purpose/scope |
| `definition` | `str` | Formal definition |
| `applicability` | `list[str]` | Contexts/problems where this item applies |
| `prerequisites` | `list[str]` | Required data, inputs, or conditions before use |
| `limitations` | `list[str]` | Known blind spots, caveats, or failure modes |
| `source` | `str` | Citation name (book, journal, internal DB, etc.) |
| `source_url` | `str \| None` | Optional URL (must be real; `None` if offline/internal/unavailable) |
| `author_or_organization` | `str` | Author or publishing organization |
| `publication_date` | `str \| None` | ISO date/year (`YYYY` or `YYYY-MM-DD`) if known |
| `last_verified_at` | `str \| None` | ISO timestamp of human/domain verification (`None` if unverified) |
| `version` | `str` | Semantic version (e.g., `1.0.0`) |
| `language` | `str` | ISO language code (`en`, `vi`) |
| `reliability_level` | `ReliabilityLevel` | `VERIFIED_AUTHORITATIVE`, `PEER_REVIEWED_OR_ESTABLISHED`, `INDUSTRY_EMPIRICAL`, `INTERNAL_OPERATIONAL`, `UNVERIFIED_DRAFT`, `LLM_GENERATED_UNVERIFIED` |
| `source_tier` | `KnowledgeSourceTier` | One of the 6 source tiers (Section 6) |
| `origin_category` | `KnowledgeOriginCategory` | `ESTABLISHED_DOMAIN_KNOWLEDGE`, `FORMULA_DEFINITION`, `INTERNAL_SYNTHETIC_DATASET`, `CONTEXT_DEPENDENT_DECISION_RULE`, `UNVERIFIED_OR_LLM_GENERATED` |
| `verification_status` | `VerificationStatus` | `verified`, `pending_review`, `unverified`, `deprecated` |

---

## 5. Specialized Knowledge Contracts (Pydantic v2)

### 5.1. `FrameworkKnowledge` (`knowledge_type="FRAMEWORK"`)
- `purpose: str`
- `inputs: list[str]`
- `applicability: list[str]` (inherited + enforced non-empty)
- `steps: list[str]` (ordered analytical steps)
- `outputs: list[str]`
- `assumptions: list[str]`
- `limitations: list[str]`
- `examples: list[str]`
- `references: list[str]`

### 5.2. `FormulaKnowledge` (`knowledge_type="FORMULA"`)
- `expression: str` (e.g., `total_revenue / total_spend`)
- `required_variables: list[str]`
- `units: str` (e.g., `ratio (x)`, `percentage (%)`, `VND`)
- `calculation_grain: str` (e.g., `campaign`, `portfolio`, `sku_period`)
- `denominator_rules: str` (explicit zero/null behavior, e.g., `if total_spend <= 0: return None`)
- `missing_data_behavior: str` (e.g., `Mark status='missing' and surface unavailable_metrics note`)
- `attribution_requirements: str`
- `assumptions: list[str]`
- `limitations: list[str]`
- `deterministic_metric_key: str | None` (binds to `MetricsTool.compute()` output key)

### 5.3. `MethodologyKnowledge` (`knowledge_type="METHODOLOGY"`)
- `research_objective: str`
- `research_design: str`
- `data_requirements: list[str]`
- `sampling_method: str`
- `procedure: list[str]`
- `analysis_method: str`
- `outputs: list[str]`
- `validity_concerns: list[str]` (internal/external validity threats)
- `limitations: list[str]`

### 5.4. `DecisionRuleKnowledge` (`knowledge_type="DECISION_RULE"`)
- `condition: str` (explicit boolean/threshold expression)
- `required_evidence: list[str]`
- `interpretation: str`
- `recommended_action: str`
- `scope: str`
- `exceptions: list[str]`
- `confidence_requirements: str`

### 5.5. `BenchmarkKnowledge` (`knowledge_type="BENCHMARK"`)
- `metric_definition: str`
- `industry: str`
- `market: str` (e.g., `Vietnam Retail Tech`)
- `channel: str`
- `segment: str`
- `period: str`
- `source: str`
- `methodology: str`
- `comparability_limitations: list[str]`
- `value_range: str | None` (optional reference range; `None` if qualitative/unmeasured)

### 5.6. `CaseStudyKnowledge` (`knowledge_type="CASE_STUDY"`)
- `organization: str`
- `industry: str`
- `market: str`
- `context: str`
- `objective: str`
- `strategy: str`
- `execution: list[str]`
- `outcomes: list[str]`
- `evidence: list[str]`
- `lessons: list[str]`
- `limitations: list[str]`

### 5.7. Remaining Types (`CONCEPT`, `PRINCIPLE`, `TERMINOLOGY`, `METRIC`, `BEST_PRACTICE`)
Each uses a lightweight specialized subclass of `BaseKnowledgeItem` (e.g., `ConceptKnowledge` with `key_elements` & `related_terms`; `MetricKnowledge` with `unit`, `direction`, `formula_id`; `BestPracticeKnowledge` with `channel`, `tactical_steps`, `anti_patterns`) and is combined into a Pydantic v2 discriminated union `KnowledgeItem` on `knowledge_type`.

---

## 6. Knowledge Source Strategy & Provenance Governance

### 6 Source Tiers (`KnowledgeSourceTier`)
1. `ACADEMIC_EDUCATIONAL` — Textbooks, peer-reviewed marketing/econometric journals.
2. `PROFESSIONAL_PUBLICATION` — Established industry bodies & marketing research institutes.
3. `GOVERNMENT_INDUSTRY_RESEARCH` — Official statistics, regulatory & market reports.
4. `COMPANY_REPORT_CASE_STUDY` — Audited/published corporate disclosures and documented case studies.
5. `INTERNAL_PROJECT_DATA` — Verified internal SQLite metrics, brand playbooks, and historical run learnings.
6. `LLM_GENERATED` — Any knowledge drafted or synthesized by an LLM.

### Provenance & Epistemological Rules
- **Quarantine Rule (Enforced in Pydantic Validator):** If `source_tier == LLM_GENERATED` or `origin_category == UNVERIFIED_OR_LLM_GENERATED`, `verification_status` MUST NOT be `verified` and `reliability_level` MUST NOT be `VERIFIED_AUTHORITATIVE` or `PEER_REVIEWED_OR_ESTABLISHED` until human review explicitly promotes it. Similarly, `origin_category == INTERNAL_SYNTHETIC_DATASET` MUST NOT be labeled `VERIFIED_AUTHORITATIVE`.
- **No Fabricated Citations:** `source_url` may be `None`; never invent DOIs, URLs, or benchmark figures.
- **Knowledge Distinction:** Separate *established principles* (high-reliability formulas/frameworks), *empirical observations* (period-bound benchmarks/case studies), and *context-dependent opinions* (tactical hypotheses).

---

## 7. 8-Step Domain-Aware Knowledge Retrieval & Application Workflow

1. **Identify Marketing Problem:** Classify user intent (e.g., KPI diagnostic, budget reallocation, brand messaging, campaign planning).
2. **Determine Relevant Domain(s):** Map to 1–3 `MarketingDomain` values (avoid broad unfocused retrieval).
3. **Select Applicable Knowledge:** Select only relevant `FRAMEWORK`, `METHODOLOGY`, `FORMULA`, or `DECISION_RULE` items (anti-mechanical rule: simple KPI lookups skip heavy strategy frameworks).
4. **Retrieve Supporting Evidence:** Query `KnowledgeRegistry` (structured) + Hybrid RAG (unstructured) + SQLite (`DatabaseTool`).
5. **Verify Prerequisites & Data Availability:** Check `prerequisites` and `required_variables` against available SQLite columns (e.g., flag `CTR`/`CPC` as missing rather than estimating).
6. **Apply Deterministic Calculations:** Bind `FormulaKnowledge.deterministic_metric_key` to `MetricsTool.compute()` outputs.
7. **Explain Assumptions & Limitations:** Surface `assumptions`, `limitations`, and `comparability_limitations` in the response.
8. **Produce Evidence-Grounded Recommendations:** Attach `knowledge_id` + `source` citations; abstain when evidence/score is below threshold.

---

## 8. Phased Implementation Priorities

| Phase | Marketing Knowledge Scope |
|---|---|
| **Phase 1** | Define `src/core/knowledge/` (`taxonomy.py`, `schemas.py`, `interfaces.py`, `registry.py`) and minimum foundational seed files under `config/knowledge/` (~10–12 core items: ROAS, ROI, Conversion Rate, CPA, AOV formulas; SWOT & STP frameworks; Budget Reallocation & Missing-Metric decision rules; Di Dong Viet internal concept/terminology). |
| **Phase 2** | Multi-format ingestion + indexing (`src/rag/parsers.py`, `processing.py`), Pure-Python BM25 + ChromaDB RRF + 11-type `SpecializedKnowledgeRouter`, `CitationValidator` & 7-state `AbstentionEvaluator`, and canonical SQLite `KnowledgeLifecycleService` + `KnowledgeIndexSynchronizer` (M1–M3 implemented; M4 benchmark pending). |
| **Phase 3** | Integrate domain-aware 8-step knowledge selection, prerequisite verification, and anti-mechanical checks into `Planner`, `WorkflowExecutor`, and `ResultValidator`. |
| **Phase 4** | Evaluate knowledge retrieval (Precision@K, Recall@K, MRR), formula accuracy, framework/methodology selection accuracy, and citation grounding; log `knowledge_ids_used` in traces. |
| **Phase 5** | Enforce governance (LLM-generated quarantine, staleness alerts on `last_verified_at`), prompt-injection sanitization on ingested knowledge, and access controls. |
