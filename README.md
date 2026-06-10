# AI Marketing Intelligence Dashboard

AI Marketing Intelligence Dashboard is a demo-ready full-stack application that turns structured marketing data into executive-facing KPI views, multi-agent insight summaries, strategic recommendations, and persisted report artifacts.

The project is designed for GitHub and CV presentation:

- deterministic KPI computation from a SQLite marketing dataset
- safe SQL evidence and optional vector evidence for agent reasoning
- mock mode for reproducible local demos without API keys
- live-provider mode for NVIDIA NIM / OpenRouter backed runs
- React dashboard with Overview, Analytics, Agents, Research, and Reports pages
- persistent report and dashboard artifacts for every successful pipeline run

## Executive Summary

The system combines three ideas:

1. deterministic analytics for business-critical numbers such as revenue, profit, ROAS, ROI, conversion rate, CPA, AOV, campaign rankings, and product rankings
2. guarded AI orchestration for retrieval routing, multi-agent synthesis, and executive narrative generation
3. a polished dashboard surface for demoing pipeline output, run telemetry, charts, recommendations, logs, and report previews

The result is a portfolio-grade AI/data engineering project that demonstrates backend orchestration, data safety, persistence, and frontend productization in one repo.

## Key Features

- FastAPI backend with health, pipeline, dashboard, report, run-history, and SSE endpoints
- deterministic KPI engine grounded in SQLite data
- SQL guardrails that only allow read-only `SELECT` access
- optional vector retrieval over brand knowledge in ChromaDB
- multi-agent insight generation for analytics, research, campaign performance, product strategy, and synthesis
- deterministic executive report export for every successful run
- persisted dashboard JSON, report markdown, run metadata, route trace, and agent logs
- React/Vite dashboard with stable demo pages and report preview
- mock mode that completes without external API keys
- smoke-testable local workflow and Docker packaging

## Architecture Overview

High-level runtime flow:

```mermaid
flowchart LR
    UI["React Dashboard"] --> API["FastAPI API"]
    API --> PIPE["ObsidianPipelineService"]
    PIPE --> DB["DatabaseTool"]
    DB --> SQLITE[(marketing_intelligence.db)]
    PIPE --> KPI["MetricsTool"]
    PIPE --> ROUTER["MarketingRouterAgent"]
    ROUTER --> SQL["Safe SQL evidence"]
    ROUTER --> VECTOR["BrandKnowledgeDB / ChromaDB"]
    PIPE --> AGENTS["Multi-agent reasoning"]
    AGENTS --> MODELS["NVIDIA NIM / OpenRouter / mock"]
    PIPE --> REPORT["ReportExportTool"]
    PIPE --> MEMORY[(memory.db)]
    PIPE --> ARTIFACTS["data/processed/"]
```

Primary source files:

- backend entrypoint: `app.py`
- CLI/runtime entrypoint: `main.py`
- pipeline orchestration: `src/obsidian/pipeline.py`
- deterministic metrics: `src/obsidian/metrics.py`
- persistence: `src/obsidian/repository.py`
- report export: `src/obsidian/reporting.py`
- SQL/vector routing: `src/obsidian/router_agent.py`
- frontend app shell: `frontend/src/layout/Layout.jsx`

For a deeper code-aligned architecture walkthrough, see [docs/architecture.md](docs/architecture.md) and [docs/system_documentation.md](docs/system_documentation.md).

## Tech Stack

### Backend

- Python 3.11
- FastAPI
- Uvicorn
- Pydantic
- SQLite
- OpenAI-compatible client
- DDGS
- ChromaDB

### Frontend

- React 19
- Vite 8
- React Router
- Chart.js
- react-chartjs-2
- TailwindCSS

### Tooling

- pytest
- Playwright
- Docker Compose

## Repository Structure

```text
.
|-- app.py
|-- main.py
|-- config/
|-- data/
|   |-- raw/marketing_intelligence.db
|   |-- memory.db
|   |-- chromadb/
|   `-- processed/
|-- docs/
|   |-- architecture.md
|   |-- system_documentation.md
|   `-- assets/screenshots/
|-- frontend/
|-- infra/
|   `-- docker/
|-- scripts/
|-- src/
|   |-- config.py
|   |-- init_db.py
|   |-- memory.py
|   |-- tools.py
|   |-- vector_db.py
|   `-- obsidian/
`-- tests/
```

## Runtime Modes

### Mock Mode

Recommended for local demos and CI-style verification.

- no external model key required
- deterministic fallback responses
- DDGS can be disabled
- pipeline still persists report, dashboard, and logs

Typical settings:

```env
ENABLE_MOCK_LLM=true
DDGS_ENABLED=false
MODEL_PROVIDER=auto
```

### Live Provider Mode

Use this when you want real provider-backed reasoning.

- NVIDIA NIM is the primary OpenAI-compatible path
- OpenRouter is the backup/fallback chain
- DDGS can be enabled for external market signals
- API keys are required

Typical settings:

```env
ENABLE_MOCK_LLM=false
DDGS_ENABLED=true
MODEL_PROVIDER=auto
NVIDIA_API_KEY=...
OPENROUTER_API_KEY=...
```

## Environment Variables

Templates:

- `.env.example`
- `.env.local.example`
- `production.env.example`

Most important variables:

| Variable | Purpose |
|---|---|
| `ENABLE_MOCK_LLM` | switch between deterministic mock mode and provider-backed mode |
| `DDGS_ENABLED` | enable or disable web research |
| `MODEL_PROVIDER` | provider preference order |
| `NVIDIA_API_KEY` | NVIDIA NIM credential |
| `NVIDIA_NIM_API_KEY` | alternate NVIDIA credential name |
| `OPENROUTER_API_KEY` | OpenRouter credential |
| `NVIDIA_RPM_LIMIT` | rate-limit guard for NVIDIA requests |
| `OPENROUTER_RPM_LIMIT` | rate-limit guard for OpenRouter requests |
| `LLM_MAX_TOKENS` | max generation tokens |
| `LLM_TIMEOUT_SECONDS` | model timeout |
| `CORS_ALLOW_ORIGINS` | browser access policy |
| `ENABLE_VECTOR_HEALTHCHECK` | optional ChromaDB health inspection |

## Local Setup

### 1. Create the Python environment

PowerShell:

```powershell
.\scripts\setup.ps1
```

bash:

```bash
./scripts/setup.sh
```

### 2. Install frontend dependencies

```powershell
cd frontend
npm install
```

### 3. Configure mock mode or live mode

For a demo-first run, start with mock mode in `.env.local`.

## Run the Backend

```powershell
.\venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Backend health endpoint:

```text
http://127.0.0.1:8000/api/health
```

## Run the Frontend

```powershell
cd frontend
npm run dev
```

Frontend URL:

```text
http://127.0.0.1:5173
```

Vite is configured to proxy `/api` requests to the FastAPI backend on port `8000`.

## Docker

Build and run:

```powershell
docker compose -f infra/docker/docker-compose.yml up --build
```

Useful validation commands:

```powershell
docker compose -f infra/docker/docker-compose.yml config
docker compose -f infra/docker/docker-compose.yml build
```

## Testing and Smoke Verification

### Backend tests

```powershell
.\venv\Scripts\python.exe -m pytest -q
```

### Bytecode/compile check

```powershell
.\venv\Scripts\python.exe -m compileall app.py main.py src tests
```

### Frontend production build

```powershell
cd frontend
npm run build
```

### Local mock smoke test

```powershell
.\venv\Scripts\python.exe scripts\smoke_local.py --mode mock
```

The smoke test verifies:

- backend health
- pipeline completion
- dashboard payload population
- persisted report availability
- run-history visibility

## API Overview

Main endpoints:

- `GET /api/health`
- `POST /api/run-pipeline`
- `GET /api/pipeline-status`
- `GET /api/agent-logs`
- `GET /api/dashboard-data`
- `GET /api/reports`
- `GET /api/report/{report_id}`
- `GET /api/model-info`
- `GET /api/run-history`
- `GET /api/stream/pipeline-status`
- `GET /api/stream/agent-logs`

Expected successful pipeline behavior:

1. `POST /api/run-pipeline` queues a run
2. the pipeline computes deterministic KPIs from SQLite data
3. route trace and safe SQL/vector evidence are collected
4. multi-agent outputs and recommendations are generated
5. a deterministic executive report is written to `data/processed/`
6. dashboard JSON and agent logs are persisted under `data/processed/obsidian_runs/`
7. the latest run becomes visible through `health`, `dashboard-data`, `reports`, and `run-history`

## Screenshots

Recommended README assets:

- `docs/assets/screenshots/overview.png`
- `docs/assets/screenshots/analytics.png`
- `docs/assets/screenshots/agents.png`
- `docs/assets/screenshots/reports.png`
- `docs/assets/screenshots/report-preview.png`

Current demo captures:

![Overview](docs/assets/screenshots/overview.png)
![Analytics](docs/assets/screenshots/analytics.png)
![Agents](docs/assets/screenshots/agents.png)
![Reports](docs/assets/screenshots/reports.png)
![Report Preview](docs/assets/screenshots/report-preview.png)

If you need to regenerate screenshots manually:

1. start the backend on `127.0.0.1:8000`
2. start the frontend on `127.0.0.1:5173`
3. run a successful mock pipeline
4. capture `Overview`, `Analytics`, `Agents`, `Research`, and `Reports`
5. store the images under `docs/assets/screenshots/`

## Demo Workflow

The fastest reliable demo path is:

1. set `ENABLE_MOCK_LLM=true`
2. start the backend
3. start the frontend
4. open the dashboard
5. click `Run Intelligence Pipeline`
6. wait for SSE updates to reach `COMPLETED`
7. show:
   - Overview for KPI cards and recommendation
   - Analytics for deterministic charts
   - Agents for route trace and logs
   - Research for market-signal/recommendation output
   - Reports for persisted report preview

You can also demo the chat-style entry flow from `frontend/src/App.jsx` with prompts such as:

- `Analyze the highest-ROI campaign and recommend budget reallocation.`
- `Create a concise AI marketing dashboard summary with KPI insights and recommendations.`
- `Look up internal brand guidance and suggest messaging for a flagship campaign.`

## Known Limitations

- `CTR` and `CPC` are intentionally missing-by-design because the current schema does not contain click or impression data
- mock mode uses deterministic fallback responses, so it is ideal for demos but not a substitute for live-provider evaluation
- DDGS market research is optional and may return no result depending on network/provider conditions
- internal module names still use `obsidian` in several paths to avoid risky refactors, but user-facing product copy has been cleaned up
- ChromaDB retrieval depends on local vector dependencies and indexed content under `data/raw/marketing_content/`
- the SQLite dataset is synthetic demo data, not production telemetry

## CV-Oriented Project Highlights

- designed and implemented a full-stack AI analytics product with deterministic and LLM-assisted layers
- enforced SQL safety and evidence-grounded reasoning rather than allowing unrestricted model-generated queries
- built persistent artifact handling for report generation, dashboard state, run history, and agent logs
- supported both deterministic mock-mode demos and live-provider extensibility
- delivered a frontend suitable for product screenshots and technical portfolio presentation

## License

This repository includes a `LICENSE` file. Review it before publishing derivative work or redistributing the project.
