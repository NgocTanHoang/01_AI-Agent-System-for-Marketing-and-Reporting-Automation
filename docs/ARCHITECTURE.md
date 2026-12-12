# Architecture

The web application is a modular monolith. [app.py](../app.py) owns one repository and one [CorePipelineService](../src/core/pipeline.py) per process. [main.py](../main.py) calls the same service synchronously. The optional Compose worker runs that CLI once. It does not consume jobs from the web process.

## From a question to a decision

```mermaid
flowchart TD
    U["React workspace or dashboard"] -->|POST /api/run-pipeline| API["FastAPI · validate and check active run"]
    API -->|202 and run_id| U
    API --> T["Background thread · load SQLite snapshot"]
    T --> R{"Marketing Router Agent"}
    R -->|sql| SQL["Guarded SELECT and scoped sales rows"]
    R -->|vector| G{"RetrievalGateway"}
    R -->|hybrid| SQL
    R -->|hybrid| G
    G -->|v1| V["BrandKnowledgeDB"]
    G -->|v2| K["Registry and/or published chunks · dense + BM25"]
    K --> E["Validate citations and evaluate abstention"]
    SQL --> M["Deterministic MetricsTool"]
    T --> M
    V --> A["Select analysis branch"]
    M --> A
    E --> A
    A --> F["Response, dashboard and Markdown report"]
    F --> P["Processed files, traces and run history"]
    T -.-> S["State and agent logs"]
    A -.-> S
    S -->|SSE or GET| U
    P -->|GET by run or report ID| U
```

[PipelineRunRequest](../src/core/schemas.py) accepts a query of up to 4,000 characters, `analysis_mode` and `data_source`. The API returns before completion. A process lock prevents a second simultaneous run. A busy request can receive HTTP 409. [PipelineStateManager](../src/core/utils/state_manager.py) marks a persisted running job failed on restart. Clients read `/api/pipeline-status`, `/api/agent-logs` or the corresponding `/api/stream/` endpoints. These are status and log events, not model tokens.

### Routing and numerical scope

1. [MarketingRouterAgent](../src/core/router_agent.py) selects SQL, vector or both. The pipeline can retry empty evidence and apply a requested source override. The **Hybrid** selector combines SQL and knowledge. The independently configured **hybrid retrieval mode** combines dense and lexical ranks within RAG v2.
2. [DatabaseTool](../src/core/repository.py) checks dynamic SQL for one SELECT, rejects blocked objects, operations and comment syntax, adds `LIMIT 50` when a numeric limit is absent and executes through a read-only connection. The router can request two corrections before falling back to static SQL. Repository initialization can still create indexes.
3. For recognized SQL/hybrid KPI questions, [sql_scope.py](../src/core/sql_scope.py) detects dates, years, months or quarters with a year, and named regions. When time or region activates a scope it can also restrict matched models. It selects rows with bound parameters and a half-open `launch_date` interval. The pipeline computes a scoped snapshot and prioritizes its evidence or a no-data message. A model name alone does not activate this branch.
4. [MetricsTool](../src/core/metrics.py) computes values in Python. [metrics.yaml](../config/knowledge/metrics.yaml) and the [registry](../src/core/knowledge/registry.py) describe availability, formulas and caveats. In the seeded schema, attributed revenue sums only sales with a campaign ID.

| Availability in code | Interpretation | Examples |
|---|---|---|
| `SUPPORTED` | Directly computable | Revenue = sum of units × unit price. ASP = revenue / units sold. |
| `PARTIALLY_SUPPORTED` | Estimate, labelled Proxy in the UI | ROAS proxy = attributed revenue / budget. ROI proxy = (attributed revenue − budget) / budget. Budget differs from actual spend. |
| `UNSUPPORTED` | Inputs missing | AOV lacks orders, CTR lacks clicks and impressions, true profit lacks costs. |

### What “6+1” executes

The +1 is the router. [MarketingAgents.AGENT_SEQUENCE](../src/core/agents.py) contains six analysis roles. Report export is a [tool](../src/core/tool_registry.py). The service chooses a branch after preparing metrics and domain context.

```mermaid
flowchart LR
    Q{"Branch in run_pipeline_sync"} -->|Fast-track| D["Data Analyst"]
    Q -->|Non-fast vector without KPI| C["Creative Researcher"]
    Q -->|Other full runs| P["Parallel specialists"]
    P --> D2["Data Analyst"]
    P --> M["Market Research"]
    P --> B["Campaign Performance"]
    P --> S["Product Strategy"]
    P --> R["Creative Researcher"]
    D2 & M & B & S & R --> J["Gather results"]
    J --> I["Insight Synthesizer"]
    C --> I
    I --> O["Response and report assembly"]
    D --> O
```

[Pipeline orchestration](../src/core/pipeline.py) uses `asyncio.to_thread` and `gather` for the five parallel roles. Auto uses a simple-lookup check. Full disables fast-track but retains the specialized vector branch. [Prompt templates](../config/prompts/agents.yaml), [structured schemas](../src/core/schemas_agents.py), the [gateway](../src/core/llm/gateway.py) and [fallbacks](../src/core/fallbacks/) separate model output from computation. [Reporting](../src/core/reporting.py) and the [dashboard builder](../src/core/utils/dashboard_builder.py) consume run outputs. [Repository persistence](../src/core/repository.py) writes `report_<run_id>_<timestamp>.md` and `agent_traces/<run_id>_{dashboard,agent_logs}.json` under `data/processed`. State uses `pipeline_state.json`. [JSONL tracing](../src/observability/tracer.py) uses `traces/`.

## RAG v2 and evidence

- [RetrievalGateway](../src/rag/runtime_adapter.py) resolves an explicit override, then `RAG_V2_ENABLED`, then configuration. The [checked-in setting](../config/pipeline.json) is off. V1 uses [BrandKnowledgeDB](../src/vector_db.py).
- [Specialized routing](../src/rag/domain_router.py) uses the [YAML registry](../config/knowledge/) and corpus search. The [service](../src/rag/service.py) checks published, non-deleted corpus hits against the lifecycle store. Registry entries have a separate source of truth.
- [Dense retrieval](../src/rag/dense_retriever.py) defaults to hash vectors. A configured sentence transformer uses a separate collection suffixed with a model digest. An unavailable model falls back to hash. [BM25](../src/rag/bm25.py) uses a persisted lexical index. [Hybrid retrieval](../src/rag/hybrid_retriever.py) deduplicates hits, applies evidence filters and combines available ranks as `sum(weight / (k + rank))`. [Defaults](../src/config.py) request 20 candidates per backend, `k=60` and five final hits.
- [CitationBuilder and CitationValidator](../src/rag/citations.py) associate hits with source, version, chunk and content hash. [AbstentionEvaluator](../src/rag/abstention.py) tests provenance, evidence relevance, conflicts, metric support and coverage. Partial evidence can permit a limited answer. [Context budgeting](../src/rag/context_budget.py) and the pipeline scope evidence per agent. A pure vector result with `can_answer=false` gets an explicit refusal. Hybrid runs can still return supported SQL results. Claim checks and citation validity do not prove every sentence of a report.

## Knowledge publication

```mermaid
flowchart TD
    U["POST /api/knowledge/upload"] --> V["Check filename, size, signature and type"]
    V --> N["Extract, normalize, flag suspicious text, classify and chunk"]
    N --> D["DRAFT"]
    N --> X["QUARANTINED for restricted sources"]
    D -->|submit_for_review| P["PENDING_REVIEW"]
    P -->|verify| H["VERIFIED"]
    H -->|publish| T["SQLite transaction · PUBLISHED, audit and sync record"]
    T --> I["After commit · sync_source"]
    I --> A["Chroma collection"]
    I --> B["bm25_index_v2.json"]
    A & B --> C["Check sync status and drift"]
    C -->|Operator requests reindex| R["Rebuild from published chunks"]
```

[Upload routes](../src/api/knowledge_routes.py) use [parsers](../src/rag/parsers.py) and [processing](../src/rag/processing.py). Detection produces warnings during normalization. [Untrusted context wrapping](../src/rag/sanitization.py) also runs during agent prompt preparation. A warning alone does not quarantine a document. [Lifecycle policy](../src/rag/lifecycle.py) restricts transitions, including direct publication of quarantined material. [Index sync](../src/rag/index_sync.py) runs after the SQLite commit, so index failures can leave drift. [CLI bootstrap](../src/rag/bootstrap.py) automatically verifies and publishes trusted fixture text. It bypasses manual review.

## Data model

Paths below assume the default data directory. Types follow the SQLite declarations. PK, FK and UK indicate primary, foreign and unique keys. The memory association is logical only.

### Marketing · `raw/marketing_intelligence.db`

[DDL and seed generator](../src/init_db.py) · [snapshot reads](../src/core/repository.py)

```mermaid
erDiagram
    marketing_campaigns |o..o{ sales : attributes
    competitor_products {
        INTEGER id PK
        TEXT brand
        TEXT model_name
        TEXT key_features
        TEXT price_segment
        REAL current_price
        INTEGER release_year
        TEXT strengths
        TEXT weaknesses
    }
    marketing_campaigns {
        INTEGER id PK
        TEXT campaign_name
        TEXT channel
        REAL budget
        INTEGER reach
        INTEGER conversions
        REAL roi
        TEXT status
        DATE start_date
        DATE end_date
    }
    social_sentiment {
        INTEGER id PK
        TEXT keyword
        REAL positive_score
        REAL negative_score
        INTEGER total_mentions
        TEXT top_complaint
        TEXT trending_platform
        TEXT top_emotion
    }
    sales {
        INTEGER id PK
        TEXT brand
        TEXT model_name
        TEXT spec_variant
        INTEGER units_sold
        REAL unit_price
        TEXT region
        TEXT customer_age_group
        TEXT payment_method
        DATE launch_date
        INTEGER campaign_id FK
        TEXT price_bin
    }
    sales_performance {
        INTEGER id PK
        TEXT model_name
        INTEGER units_sold
        REAL revenue
        TEXT month_period
    }
```

A sale is a multi-unit batch by date, model, variant and segment. Each sale can reference one campaign. One campaign can have many sales. Performance rows aggregate model/month. Sentiment rows summarize keyword observations. Competitor rows describe a product offering. Model names are labels, with no foreign key across those three tables.

### Memory · `memory.db`

[Initialization and migrations](../src/memory.py) add `pinned` and `user_query` to run history.

```mermaid
erDiagram
    run_history |o..o{ learning_signals : "logical run_id"
    learning_signals {
        INTEGER id PK
        TEXT run_id
        TEXT insight_type
        TEXT learning_content
        TEXT severity
        INTEGER resolved
        DATETIME timestamp
    }
    run_history {
        INTEGER id PK
        TEXT run_id UK
        TEXT market_topic
        TEXT report_filename
        INTEGER report_length
        INTEGER qa_passed
        INTEGER reflection_loops
        INTEGER signals_written
        REAL duration_seconds
        TEXT error_message
        DATETIME timestamp
        INTEGER pinned
        TEXT user_query
    }
```

One history row per unique run ID. A run may generate multiple learning signals. `learning_signals.run_id` is nullable and has no FK constraint. The same run ID links artifacts in the filesystem by convention.

### Knowledge · `knowledge_lifecycle.db`

[CanonicalKnowledgeStore](../src/rag/lifecycle_store.py) owns these tables.

```mermaid
erDiagram
    knowledge_sources ||--o{ knowledge_versions : versions
    knowledge_sources ||..o{ knowledge_audit_logs : events
    knowledge_sources ||..o{ index_sync_records : syncs
    knowledge_sources {
        TEXT source_id PK
        TEXT knowledge_id
        TEXT title
        TEXT knowledge_type
        TEXT domain
        TEXT category
        TEXT source_ref
        TEXT source_uri
        TEXT source_tier
        TEXT origin_category
        TEXT reliability_level
        TEXT active_version
        TEXT published_version
        TEXT lifecycle_status
        INTEGER is_deleted
        TEXT derived_from_source_id
        TEXT derived_from_version
        TEXT human_review_evidence_ref
        TEXT created_at
        TEXT updated_at
    }
    knowledge_versions {
        TEXT source_id PK, FK
        TEXT version PK
        TEXT content_hash
        TEXT lifecycle_status
        TEXT chunks_json
        TEXT created_at
        TEXT created_by
        TEXT reason
        TEXT idempotency_key
    }
    knowledge_audit_logs {
        INTEGER id PK
        TEXT operation_id
        TEXT actor
        TEXT action
        TEXT source_id FK
        TEXT version
        TEXT previous_status
        TEXT new_status
        TEXT timestamp
        TEXT reason
    }
    index_sync_records {
        TEXT sync_id PK
        TEXT source_id FK
        TEXT version
        TEXT target_action
        TEXT dense_status
        TEXT bm25_status
        TEXT overall_status
        TEXT error_message
        TEXT idempotency_key
        TEXT updated_at
    }
```

One source row holds current pointers. One version row holds an ordered chunk payload per source/version pair. Each audit row describes a transition and each sync row a requested index action. Audit and sync have source FKs only. Version idempotency keys are unique per source when present, sync idempotency keys globally when present. `published_version` and derivative references are application-managed.

Published chunks feed `chromadb/` (default collection `marketing_knowledge_v2`) and `chromadb/bm25_index_v2.json`. Source IDs, versions and chunk IDs connect derived indexes to the lifecycle store. No database FK crosses a file boundary.

## Core feature matrix

Routes are registered by [app.py](../app.py). All API paths below start with `/api`. [React routing](../frontend/src/RootRouter.jsx) and the [fetch client](../frontend/src/api/api.js) define the UI contract.

| Audience | Feature | Method and path | Implementation |
|---|---|---|---|
| Marketing | Ask a question, choose mode and source | `POST /run-pipeline` | [Workspace](../frontend/src/App.jsx), [pipeline](../src/core/pipeline.py) |
| Marketing | Follow status and logs | `GET /stream/pipeline-status`, `GET /stream/agent-logs` | [API](../app.py), [layout](../frontend/src/layout/Layout.jsx) |
| Marketing | KPI cards, charts and recent runs | `GET /dashboard-data`, `GET /run-history` | [Overview](../frontend/src/pages/Overview.jsx), [state](../src/core/utils/state_manager.py) |
| Marketing | Search, preview, export Markdown and print | `GET /reports`, `GET /report/{report_id}` | [Reports](../frontend/src/pages/Reports.jsx), [repository](../src/core/repository.py) |
| Marketing | Reopen or pin a run | `GET /runs`, `GET /runs/{run_id}`, `PATCH /runs/{run_id}/pin` | [Run routes](../src/api/runs_routes.py), [workspace](../frontend/src/App.jsx) |
| AI / operations | Examine evidence and diagnostics | `GET /runs/{run_id}`, `GET /agent-logs` | [Evidence](../frontend/src/components/EvidenceViewer.jsx), [telemetry](../frontend/src/components/TelemetryPanel.jsx) |
| AI / operations | Upload, inspect and review | `POST /knowledge/upload`, `GET /knowledge/items`, `GET /knowledge/items/{source_id}`, `POST /knowledge/items/{source_id}/transition` | [Knowledge](../frontend/src/pages/Knowledge.jsx), [routes](../src/api/knowledge_routes.py) |
| AI / operations | Inspect or rebuild indexes | `GET /knowledge/status`, `POST /knowledge/reindex` | [Sync](../src/rag/index_sync.py), [routes](../src/api/knowledge_routes.py) |
| AI / operations | Change runtime settings | `GET /settings`, `PUT /settings` | [Settings](../frontend/src/pages/Settings.jsx), [routes](../src/api/settings_routes.py) |
| AI / operations | Check service readiness and model configuration | `GET /health`, `GET /ready`, `GET /model-info` | [API](../app.py), [health check](../infra/healthcheck.py) |

## Security boundaries

[Middleware](../app.py) adds request IDs, CORS and [in-process rate limits](../src/api/security.py) per client IP per minute for pipeline starts (30), uploads (20) and reindexing (10). Rejections include HTTP 429 and Retry-After. [Redaction](../src/core/utils/redaction.py) filters sensitive patterns on selected output paths. [Browser sanitization](../frontend/src/utils/sanitizeHtml.js) filters rendered Markdown. These controls do not establish identity or tenancy. Place authentication and authorization in front of all routes before sharing access. See [security policy](../SECURITY.md) and [limitations](KNOWN_LIMITATIONS.md).
