# System Documentation

## 1. Overview

Obsidian Intelligence System la mot AI marketing intelligence MVP ket hop:

- FastAPI backend de expose API, health check, run status, logs, report access va SSE stream
- pipeline orchestration trong `src/obsidian/pipeline.py`
- deterministic KPI engine tren SQLite marketing dataset
- multi-agent reasoning layer co model routing, SQL evidence va vector evidence
- React dashboard trong `frontend/`
- memory layer rieng de ghi learning signals va run audit trail
- ChromaDB de luu brand knowledge va few-shot report history

Muc tieu cua he thong:

1. bien sales/campaign/sentiment data thanh insight marketing co the hanh dong
2. giu KPI cot loi la deterministic, khong de LLM tu che so
3. ho tro ca mock mode va live provider mode
4. surface ket qua qua dashboard, report preview, run history va telemetry

## 2. Repository Structure

```text
.
|-- app.py                       # FastAPI application entrypoint
|-- main.py                      # CLI/runtime pipeline entrypoint
|-- config/pipeline.json         # runtime pipeline overrides
|-- data/
|   |-- raw/marketing_intelligence.db   # business SQLite database
|   |-- chromadb/                      # vector persistence
|   |-- memory.db                      # learning signals + run history
|   `-- processed/                     # persisted reports/state/artifacts
|-- docs/
|   |-- architecture.md
|   `-- system_documentation.md
|-- frontend/                   # React + Vite dashboard
|-- infra/docker/              # Docker packaging
|-- scripts/                   # setup/dev/smoke and helper scripts
|-- src/
|   |-- config.py
|   |-- init_db.py
|   |-- memory.py
|   |-- tools.py
|   |-- vector_db.py
|   `-- obsidian/
|       |-- agents.py
|       |-- llm.py
|       |-- metrics.py
|       |-- pipeline.py
|       |-- reporting.py
|       |-- repository.py
|       |-- router_agent.py
|       |-- schemas.py
|       `-- search.py
`-- tests/                      # API, pipeline, DB, contract tests
```

## 3. High-Level Architecture

```mermaid
flowchart LR
    UI["React Dashboard"] --> API["FastAPI app.py"]
    API --> PIPE["ObsidianPipelineService"]
    PIPE --> REPO["DatabaseTool"]
    REPO --> DB[(marketing_intelligence.db)]
    PIPE --> METRICS["MetricsTool"]
    PIPE --> ROUTER["MarketingRouterAgent"]
    ROUTER --> SQLTOOLS["EnterpriseDataTools"]
    ROUTER --> VDB["BrandKnowledgeDB"]
    PIPE --> AGENTS["ObsidianAgents"]
    AGENTS --> LLM["ModelRouterTool"]
    PIPE --> SEARCH["DDGSSearchTool"]
    PIPE --> MEMORY["memory.db"]
    PIPE --> STATE["data/processed/obsidian_pipeline_state.json"]
    VDB --> CHROMA[(ChromaDB)]
```

## 4. Runtime Modes

### 4.1 Mock mode

- controlled by `ENABLE_MOCK_LLM=true`
- `ModelRouterTool.complete()` tra deterministic fallback thay vi goi provider that
- DDGS co the tat bang `DDGS_ENABLED=false`
- la mode chinh cho local demo, test va CI-friendly verification

### 4.2 Live mode

- su dung NVIDIA NIM OpenAI-compatible endpoint lam primary path
- OpenRouter la backup/fallback chain
- co RPM limit, timeout, provider selection va profile-specific temperature
- chi bat khi co API key hop le

## 5. Backend Components

### 5.1 `app.py`

Trach nhiem:

- khoi tao `DatabaseTool` va `ObsidianPipelineService`
- dam bao DB ton tai, neu thieu thi goi `init_db()`
- expose REST API va SSE endpoints
- add CORS middleware

Main endpoints:

- `GET /`
- `GET /api/health`
- `POST /api/run-pipeline`
- `POST /run` legacy alias
- `GET /api/pipeline-status`
- `GET /api/agent-logs`
- `GET /api/dashboard-data`
- `GET /api/reports`
- `GET /api/report/{report_id}`
- `GET /api/model-info`
- `GET /api/run-history`
- `GET /api/stream/pipeline-status`
- `GET /api/stream/agent-logs`
- `GET /api/pipeline-logs` legacy alias
- `GET /api/social-posts` legacy alias
- `GET /api/kpi-summary` legacy alias

### 5.2 `main.py`

Trach nhiem:

- CLI/runtime entrypoint cho pipeline
- goi `ObsidianPipelineService.run_pipeline_sync()`
- co helper `_ensure_signal_updates()` de bo sung learning signals khi report chua tao du 3 signal

### 5.3 `src/config.py`

Trach nhiem:

- define path anchors: `PROJECT_ROOT`, `DATA_DIR`, `RAW_DATA_DIR`, `PROCESSED_DATA_DIR`, `LOGS_DIR`
- load `.env` va `.env.local`
- define LLM defaults, timeout, retry, DB pragmas
- merge `config/pipeline.json` vao default settings
- expose `get_runtime_model_info()` va `validate_config()`

### 5.4 `src/init_db.py`

Trach nhiem:

- tao synthetic marketing database
- seed du lieu reproducible bang `random.seed(42)` va `Faker.seed(42)`
- tao 5 bang business chinh

## 6. Database Layer

He thong dang co 3 lop persistence rieng:

1. `data/raw/marketing_intelligence.db`
2. `data/memory.db`
3. `data/chromadb/`

### 6.1 Business SQLite: `marketing_intelligence.db`

Schema thuc te:

#### `competitor_products`

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | id |
| `brand` | TEXT | thuong hieu doi thu |
| `model_name` | TEXT | ten may |
| `key_features` | TEXT | dac diem chinh |
| `price_segment` | TEXT | phan khuc gia |
| `current_price` | REAL | gia hien tai |
| `release_year` | INTEGER | nam ra mat |
| `strengths` | TEXT | diem manh |
| `weaknesses` | TEXT | diem yeu |

#### `marketing_campaigns`

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | campaign id |
| `campaign_name` | TEXT | ten campaign |
| `channel` | TEXT | kenh trien khai |
| `budget` | REAL | ngan sach |
| `reach` | INTEGER | do phu |
| `conversions` | INTEGER | chuyen doi |
| `roi` | REAL | return on investment |
| `status` | TEXT | Completed/Active/Planned |
| `start_date` | DATE | ngay bat dau |
| `end_date` | DATE | ngay ket thuc |

#### `sales`

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | sale id |
| `brand` | TEXT | thuong hieu |
| `model_name` | TEXT | ten san pham |
| `spec_variant` | TEXT | bien the cau hinh |
| `units_sold` | INTEGER | so luong ban |
| `unit_price` | REAL | gia don vi |
| `region` | TEXT | vung |
| `customer_age_group` | TEXT | nhom tuoi |
| `payment_method` | TEXT | hinh thuc thanh toan |
| `launch_date` | DATE | ngay launch model |
| `campaign_id` | INTEGER FK | lien ket `marketing_campaigns.id` |
| `price_bin` | TEXT | nhom gia |

#### `sales_performance`

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | id |
| `model_name` | TEXT | model |
| `units_sold` | INTEGER | so luong |
| `revenue` | REAL | doanh thu |
| `month_period` | TEXT | ky YYYY-MM |

#### `social_sentiment`

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | id |
| `keyword` | TEXT | tu khoa |
| `positive_score` | REAL | diem tich cuc |
| `negative_score` | REAL | diem tieu cuc |
| `total_mentions` | INTEGER | tong mention |
| `top_complaint` | TEXT | van de noi bat |
| `trending_platform` | TEXT | nen tang |
| `top_emotion` | TEXT | cam xuc noi bat |

### 6.2 Recommended indexes

`DatabaseTool` tu tao cac index sau khi DB ton tai:

- `idx_sales_campaign_id`
- `idx_sales_model_region`
- `idx_sales_launch_date`
- `idx_campaigns_channel_roi`
- `idx_campaigns_date_range`
- `idx_sales_performance_month_model`
- `idx_sentiment_keyword_mentions`
- `idx_competitor_model_price`

### 6.3 Memory DB: `data/memory.db`

Bang:

- `learning_signals`
- `run_history`

Muc dich:

- tach read-only business DB khoi write-heavy memory DB
- tranh race condition giua SQL query cua agent va learning signal insert
- luu audit trail run-level

### 6.4 ChromaDB

Collections:

- `brand_knowledge`
- `good_reports`

Muc dich:

- `brand_knowledge`: semantic search tren `data/raw/marketing_content/*.txt`
- `good_reports`: luu bao cao tot de lam few-shot retrieval

## 7. Data Access and Guardrails

### 7.1 `DatabaseTool`

Nang luc:

- validate schema
- apply SQLite pragmas
- open read-only connection cho query runtime
- enforce query-only execution
- block destructive SQL
- expose `schema_reference()` de SQL planner biet cot nao hop le
- load snapshot business data

Guardrails quan trong:

- chi chap nhan `SELECT`
- block `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `PRAGMA`, `VACUUM`, ...
- block truy cap `sqlite_master`, `sqlite_schema`, comment syntax `--`, `/*`
- auto them `LIMIT 50` neu query thieu LIMIT

### 7.2 `EnterpriseDataTools`

Wrapper dung cho router/agent:

- `query_marketing_db()`
- format output markdown bang `tabulate`
- convert loi SQL thanh thong diep de agent de hieu

### 7.3 `BrandKnowledgeDB`

Nang luc:

- chunk `.txt` documents
- embed bang `all-MiniLM-L6-v2`
- suy ra metadata filterable:
  - `channel`
  - `product_line`
  - `tone_of_voice`
- semantic search co `score_threshold`

## 8. Deterministic KPI Engine

`src/obsidian/metrics.py` la lop tinh KPI cot loi.

KPI duoc tinh:

- `revenue`
- `units_sold`
- `profit`
- `conversion_rate`
- `ROAS`
- `ROI`
- `CPA/CAC`
- `AOV`
- `best_selling_product`
- `worst_selling_product`
- `best_campaign`
- `worst_campaign`
- `campaign_success_score`
- `monthly_revenue`
- `product_units`
- `product_revenue`
- `campaign_sales`

KPI khong co do schema chua support:

- `CTR`
- `CPC`

Campaign success score:

```text
score =
  normalized(roi) * 0.5 +
  normalized(conversions) * 0.3 +
  normalized(reach) * 0.2
```

## 9. Agent System

### 9.1 Routing agent

`MarketingRouterAgent` quyet dinh luong:

- `sql`
- `vector`
- `hybrid`

Input:

- user query
- schema reference
- vector metadata heuristics

Output:

- route
- generated SQL query neu can
- SQL evidence
- vector evidence

### 9.2 Analysis agents

`ObsidianAgents.AGENT_SEQUENCE`:

1. `Data Analyst Agent`
2. `Market Research Agent`
3. `Campaign Performance Agent`
4. `Product Strategy Agent`
5. `Insight Synthesizer Agent`

Ngoai ra con co:

- `Artifact Composer Agent` cho on-demand document artifact

### 9.3 Agent responsibilities

| Agent | Responsibility | Input base |
|---|---|---|
| Data Analyst Agent | tom tat KPI deterministic | metrics + routed context |
| Market Research Agent | tom tat DDGS signals | user query + DDGS results + routed context |
| Campaign Performance Agent | danh gia campaign | metrics + routed context |
| Product Strategy Agent | uu tien SKU | metrics + routed context |
| Insight Synthesizer Agent | tong hop quyet dinh chien luoc | metrics + tat ca outputs truoc |
| Artifact Composer Agent | viet tai lieu theo yeu cau | route trace + multi-agent outputs |

### 9.4 Agent execution model

- foundation agents chay song song:
  - Data Analyst
  - Market Research
- strategy agents chay song song:
  - Campaign Performance
  - Product Strategy
- synthesis agent chay sau cung

## 10. Model Routing

`src/obsidian/llm.py`

Provider chain:

1. NVIDIA NIM OpenAI-compatible
2. OpenRouter preferred chain
3. deterministic fallback

Profiles:

- `routing`
- `coding`
- `reasoning`

Provider selection co anh huong den:

- model id
- temperature
- fallback order

Important environment knobs:

- `MODEL_PROVIDER`
- `ENABLE_MOCK_LLM`
- `NVIDIA_API_KEY` / `NVIDIA_NIM_API_KEY`
- `OPENROUTER_API_KEY`
- `NVIDIA_RPM_LIMIT`
- `OPENROUTER_RPM_LIMIT`
- `LLM_MAX_TOKENS`
- `LLM_TIMEOUT_SECONDS`

## 11. Search Layer

`DDGSSearchTool`:

- chi hoat dong khi `DDGS_ENABLED=true`
- lay text search ket qua qua `ddgs`
- return `title`, `url`, `snippet`, `retrieved_at`
- khi loi hoac bi tat thi return `[]`

## 12. Pipeline Flow

### 12.1 Main synchronous flow

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI
    participant Pipe as ObsidianPipelineService
    participant Repo as DatabaseTool
    participant Router as MarketingRouterAgent
    participant Search as DDGSSearchTool
    participant Agents as ObsidianAgents
    participant Memory as memory.db

    Client->>API: POST /api/run-pipeline
    API->>Pipe: run_pipeline_async(user_query)
    Pipe->>Pipe: spawn background thread
    Pipe->>Repo: load_snapshot()
    Pipe->>Pipe: compute metrics
    Pipe->>Router: gather_evidence(user_query)
    Router->>Repo: schema-aware SQL query
    Router->>Router: optional vector retrieval
    Pipe->>Search: optional DDGS search
    par Foundation agents
        Pipe->>Agents: run_data_analyst()
        Pipe->>Agents: run_market_research()
    end
    par Strategy agents
        Pipe->>Agents: run_campaign_performance()
        Pipe->>Agents: run_product_strategy()
    end
    Pipe->>Agents: run_insight_synthesizer()
    Pipe->>Pipe: build recommendations
    Pipe->>Memory: write learning signals + log run
    Pipe-->>API: status/logs available by polling or SSE
```

### 12.2 State machine

`PipelineState.status`:

- `IDLE`
- `RUNNING`
- `COMPLETED`
- `FAILED`

State payload gom:

- `run_id`
- `started_at`
- `completed_at`
- `agent_status[]`
- `route_trace`
- `response_markdown`
- `artifact`
- `error`

### 12.3 Route-aware behavior

- neu query nghieng ve KPI/doanh thu/ROI -> `sql`
- neu query nghieng ve guideline/brief/tone of voice -> `vector`
- neu can ca so lieu kinh doanh va tri thuc thuong hieu -> `hybrid`

## 13. API Documentation

### 13.1 `GET /api/health`

Response fields:

- `status`
- `database_exists`
- `processed_reports`
- `latest_report`
- `pipeline_status`
- `llm_credentials_available`
- `mock_mode`
- `checks`
- `dependencies`
- `sqlite`
- `vector_db`
- `warnings`

### 13.2 `POST /api/run-pipeline`

Request body:

```json
{
  "force": false,
  "user_query": "Phan tich KPI chien dich ROI cao nhat"
}
```

Response:

```json
{
  "run_id": "abcd1234",
  "status": "queued",
  "message": "Pipeline queued successfully."
}
```

### 13.3 `GET /api/pipeline-status`

Tra ve `PipelineState` serialized, bao gom:

- `run_id`
- `status`
- `started_at`
- `completed_at`
- `agent_status`
- `route_trace`
- `response_markdown`
- `artifact`

### 13.4 `GET /api/agent-logs`

Query param:

- `run_id` optional

Response:

```json
{
  "logs": [
    {
      "run_id": "mockrun1",
      "agent_name": "Data Analyst Agent",
      "status": "completed",
      "message": "...",
      "timestamp": "..."
    }
  ]
}
```

### 13.5 `GET /api/dashboard-data`

Tra ve `DashboardData`:

- `kpi_cards`
- `charts`
- `agent_status`
- `insights`
- `recommendations`
- `last_run`
- `route_trace`

### 13.6 `GET /api/reports`

Tra ve danh sach report persisted trong `data/processed/`.

### 13.7 `GET /api/report/{report_id}`

Tra ve 1 report record + `content`.

### 13.8 `GET /api/model-info`

Tra ve:

- `primary_model`
- `orchestrator`
- `tools`
- `backup_provider`
- `router`

### 13.9 `GET /api/run-history`

Query:

- `limit` default 20, max 100

### 13.10 SSE endpoints

- `GET /api/stream/pipeline-status`
- `GET /api/stream/agent-logs`

SSE frame format:

```text
data: {"status":"RUNNING", ...}
```

## 14. Pydantic Contracts

Chinh:

- `KPIValue`
- `ChartConfig`
- `AgentStatus`
- `Recommendation`
- `DashboardData`
- `AgentLogEntry`
- `PipelineRunRequest`
- `PipelineRunResponse`
- `ArtifactPayload`
- `PipelineState`
- `ReportRecord`
- `ReportPayload`
- `HealthPayload`

## 15. Frontend Documentation

### 15.1 Stack

- React 19
- Vite 8
- react-router-dom 7
- Chart.js 4
- react-chartjs-2
- marked
- TailwindCSS

### 15.2 Screen map

| Route/Page | File | Purpose |
|---|---|---|
| main chat/console | `frontend/src/App.jsx` | prompt-driven interaction, process sidebar, telemetry |
| layout shell | `frontend/src/layout/Layout.jsx` | fetch bootstrap data, run pipeline, nav, SSE hookup |
| overview | `frontend/src/pages/Overview.jsx` | KPI cards, highlights, recommendation, report preview |
| analytics | `frontend/src/pages/Analytics.jsx` | charts |
| agents | `frontend/src/pages/Agents.jsx` | agent status, timeline, logs |
| research | `frontend/src/pages/Research.jsx` | market signals + recommendations |
| reports | `frontend/src/pages/Reports.jsx` | list and preview reports |

### 15.3 Frontend data flow

`Layout.jsx` bootstrap:

1. goi song song:
   - `health()`
   - `modelInfo()`
   - `pipelineStatus()`
   - `dashboardData()`
   - `reports()`
   - `runHistory()`
2. xac dinh `effectiveRunId`
3. goi `agentLogs(effectiveRunId)`
4. khi `status === RUNNING` thi mo 2 `EventSource`

### 15.4 Frontend assumptions

Frontend hien nay gia dinh:

- dashboard data co the duoc persisted va doc lai
- reports co the duoc list/preview tu `data/processed/`
- run history va report existence co y nghia operational

## 16. Use Cases

### 16.1 KPI diagnostic

- User yeu cau danh gia KPI/ROI/ROAS
- Router chon `sql`
- SQL evidence duoc trich xuat
- Data/Campaign/Product/Synthesis agents tao insight
- dashboard va response markdown duoc cap nhat

### 16.2 Brand-guideline assisted brief

- User hoi brief, messaging, tone of voice
- Router chon `vector` hoac `hybrid`
- ChromaDB tra evidence brand docs
- Artifact Composer Agent co the viet tai lieu markdown theo yeu cau

### 16.3 Market signal review

- User can xu huong thi truong
- pipeline co the goi DDGS neu route can va `DDGS_ENABLED=true`
- Market Research Agent tong hop signal

### 16.4 Executive report browsing

- frontend `Reports.jsx` list artifact
- user chon report
- backend tra report markdown
- frontend render qua `marked`

## 17. Sequence Diagram: Report Browsing

```mermaid
sequenceDiagram
    participant User
    participant UI as Reports Page
    participant API
    participant Repo as DatabaseTool

    User->>UI: Select report
    UI->>API: GET /api/report/{id}
    API->>Repo: get_report(id)
    Repo-->>API: metadata + markdown content
    API-->>UI: JSON report payload
    UI->>UI: render markdown with marked
```

## 18. Deployment

### 18.1 Local

- backend: FastAPI / uvicorn
- frontend: Vite dev server

Scripts duoc README reference:

- `.\scripts\setup.ps1`
- `.\scripts\dev.ps1`
- `.\scripts\smoke.ps1`

### 18.2 Docker

- `infra/docker/docker-compose.yml`
- backend image trong `infra/docker/Dockerfile.backend`
- mount `data/` va `logs/`

## 19. Testing and Verification

Current test surfaces:

- `tests/test_app_api.py`
- `tests/test_config.py`
- `tests/test_dashboard_contract.py`
- `tests/test_database_integrity.py`
- `tests/test_healthcheck.py`
- `tests/test_main_pipeline.py`
- `tests/test_memory.py`
- `tests/test_metrics.py`
- `tests/test_reporting.py`
- `tests/test_runtime_data.py`

Verified behaviors tu test code:

- API endpoints tra shape hop le
- mock pipeline hoan tat va tra `response_markdown`
- safe SQL block destructive statements
- sqlite system table access bi chan
- vector metadata inference dung
- signal logging gan dung `run_id`

## 20. Known Gaps and As-Is Notes

Day la phan quan trong nhat de tai lieu phan anh dung implementation hien tai:

1. `docs/architecture.md` va mot phan frontend van mo ta model persisted dashboard/report artifact day du, nhung `ObsidianPipelineService.run_pipeline_sync()` hien tai khong goi `repository.save_run_artifacts()`.
2. Vi diem tren, run moi hoan tat chu yeu persist:
   - `obsidian_pipeline_state.json`
   - `memory.db` run history
   - `*_agent_logs.json`
   nhung khong chac tao report markdown/dashboard JSON moi cho moi run.
3. `Overview.jsx`, `Reports.jsx`, `run_history` va `health.processed_reports` van huu ich cho artifact cu da ton tai, nhung co the khong phan anh day du cac run moi.
4. Report exporter `ReportExportTool` van ton tai va co contract rat ro, nhung pipeline hien tai uu tien `response_markdown` chat-style va `artifact` on-demand hon la always-on persisted executive report.
5. KPI `CTR` va `CPC` khong co do schema thieu click/impression data; tai lieu va UI phai tiep tuc xem day la missing-by-design, khong phai bug.

## 21. Recommended Next Documentation Split

Neu muon tai lieu chuyen nghiep hon nua, co the tach tiep:

- `docs/api.md`
- `docs/database.md`
- `docs/agents.md`
- `docs/operations.md`
- `docs/frontend.md`

Tai lieu nay hien la ban tong hop "single source of truth" cho toan repo.
