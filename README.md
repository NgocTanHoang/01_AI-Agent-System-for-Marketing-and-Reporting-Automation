# Obsidian Intelligence System

## Overview

Obsidian Intelligence is a production-style AI marketing intelligence MVP that combines deterministic KPI computation, multi-agent analysis, market-signal research, and executive report generation.

The project is designed for three use cases:

- Portfolio showcase for AI systems, product engineering, and production readiness
- Deployable internal demo that runs in mock mode without provider keys
- Pilot-style intelligence workflow that can switch to live NVIDIA NIM or OpenRouter execution

Core value:

- Transform raw sales, campaign, sentiment, and portfolio data into an executive-ready intelligence workflow
- Preserve deterministic business metrics while using agents for narrative synthesis and strategy generation
- Expose the full workflow through a modern dashboard, persisted artifacts, Docker, and smoke-testable scripts

## Key Features

- AI multi-agent orchestration for analytics, research, strategy, synthesis, and reporting
- Deterministic KPI engine for revenue, profit, ROAS, ROI, conversion rate, and supporting charts
- Live market research with DDGS when enabled
- Strategic recommendation generation with audience, channel, budget, KPI target, risk, confidence, and action items
- Interactive dashboard with KPI cards, charts, run history, market signals, and rendered reports
- Executive report generation with SWOT, strategic insights, and next actions
- Model routing and fallback across NVIDIA NIM, OpenRouter, and deterministic mock mode
- Docker support with health checks, mounted data and logs, and restart policy
- Mock mode and live mode for development, demos, and provider-backed runs

## Screenshots

### Overview

![Overview dashboard](docs/screenshots/overview-page.png)

### Analytics

![Analytics dashboard](docs/screenshots/analytics-dashboard.png)

### Recommendations

![AI recommendations](docs/screenshots/ai-recommendations.png)

### Agent Runs

![Agent orchestration and run timeline](docs/screenshots/agent-orchestration-run-timeline.png)

### Reports

![Executive report preview](docs/screenshots/executive-report-preview.png)

Additional UI captures are available under `docs/screenshots/`.

## Architecture

See [Architecture Notes](docs/ARCHITECTURE.md) for the full system breakdown.

High-level structure:

- Backend: FastAPI API, health endpoints, run endpoints, report endpoints, and SSE streams
- Frontend: React + Vite dashboard for analytics, recommendations, run history, and report preview
- Agents: Six focused agents for analytics, research, campaign performance, product strategy, synthesis, and reporting
- Tools: Deterministic KPI, repository, search, routing, and report-export tooling
- Orchestrator: `ObsidianPipelineService` controls run lifecycle, state restoration, and artifact persistence
- Model router: NVIDIA NIM primary path, OpenRouter fallback path, deterministic mock mode
- Reporting engine: Deterministic markdown exporter with contract checks and executive structure

## Multi-Agent System

The system uses six agents with fixed responsibilities:

1. **Data Analyst Agent**: Summarizes deterministic business metrics and highlights revenue, unit, profit, and efficiency outcomes.
2. **Market Research Agent**: Retrieves and summarizes live market signals through DDGS when enabled and degrades gracefully in mock mode or search-failure scenarios.
3. **Campaign Performance Agent**: Evaluates ROI discipline, budget efficiency, and underperforming campaigns.
4. **Product Strategy Agent**: Identifies hero SKUs, remediation SKUs, and portfolio allocation actions.
5. **Insight Synthesizer Agent**: Merges KPI, campaign, product, and market context into a concise strategic view.
6. **Report Writer Agent**: Defaults to deterministic report export for stable, portfolio-grade output and can be switched to LLM-backed report writing if desired.

Workflow summary:

1. Load DB snapshot.
2. Compute deterministic KPIs.
3. Retrieve market signals.
4. Run agents in sequence.
5. Generate recommendations.
6. Export dashboard and report artifacts.
7. Surface results in API, SSE, and dashboard UI.

## Tooling Layer

- **DatabaseTool**: Validates the SQLite schema, loads snapshot data, and persists dashboard JSON, agent logs, and markdown reports
- **MetricsTool**: Computes deterministic business KPIs so the LLM never invents core numeric results
- **DDGSSearchTool**: Retrieves external market signals and falls back safely when retrieval is unavailable
- **ModelRouterTool**: Routes requests across NVIDIA NIM, OpenRouter, and deterministic mock mode while preserving a stable response contract
- **ReportExportTool**: Enforces executive report structure and adds SWOT, confidence, strategic recommendations, and next actions
- **Chart data builder equivalent**: Chart payloads are built from deterministic KPI output inside the pipeline service

## Dashboard and Analytics

The dashboard is organized into five views:

- **Overview**: KPI cards, strategic highlights, the priority recommendation, the latest report preview, and recent run history
- **Analytics**: Revenue, campaign, product, and channel charts for deterministic visual diagnostics
- **Agent Runs**: Per-agent summary cards, persisted run timeline, and the execution log stream
- **Market Signals**: Market-signal snapshot and recommendation engine output
- **Reports**: Report list and rendered executive markdown preview

## Reports

Generated reports include:

- Executive summary
- Data sources
- Campaign performance overview
- Product performance analysis
- Market and technology signals
- Key chart interpretation
- Strategic insights
- SWOT
- Recommended campaigns
- Product focus plan
- Risks and limitations
- Next actions
- DDGS source notes when live research is enabled

Sample artifacts are committed under `docs/examples/`:

- [Sample markdown report](docs/examples/obsidian_intelligence_report_sample.md)
- [Sample HTML report preview](docs/examples/obsidian_intelligence_report_sample.html)
- [Sample PDF report preview](docs/examples/obsidian_intelligence_report_sample.pdf)
- [Dashboard snapshot JSON](docs/examples/dashboard_snapshot.json)

## Tech Stack

- FastAPI
- React
- Vite
- Chart.js
- CrewAI-style agent orchestration pattern
- NVIDIA NIM
- OpenRouter
- SQLite
- ChromaDB dependency path available in the environment
- Docker
- Playwright for documentation screenshots

## Quick Start

### Requirements

- Python 3.11+
- Node.js 20+
- npm
- Docker Desktop or Docker Engine for container runs

### PowerShell

#### Setup

```powershell
.\scripts\setup.ps1
```

#### Dev Run

```powershell
.\scripts\dev.ps1
```

#### Smoke Test

```powershell
.\scripts\smoke.ps1
```

#### Docker

```powershell
docker compose -f infra/docker/docker-compose.yml up --build
```

### Bash

#### Setup

```bash
./scripts/setup.sh
```

#### Dev Run

```bash
./scripts/dev.sh
```

#### Smoke Test

```bash
./scripts/smoke.sh
```

#### Docker

```bash
docker compose -f infra/docker/docker-compose.yml up --build
```

## Environment Variables

### Mock Mode Default

Use mock mode when you want a full local demo without provider keys.

```env
ENABLE_MOCK_LLM=true
ENABLE_LLM_REPORT_WRITER=false
DDGS_ENABLED=false
```

### Live Mode

Use live mode when provider keys are available.

```env
ENABLE_MOCK_LLM=false
ENABLE_LLM_REPORT_WRITER=false
DDGS_ENABLED=true
NVIDIA_API_KEY=
OPENROUTER_API_KEY=
MODEL_PROVIDER=auto
```

Environment templates:

- `.env.example`
- `.env.local.example`
- `production.env.example`

Recommended local workflow:

- Copy `.env.local.example` to `.env.local` for mock mode
- Copy `production.env.example` to `.env` or a deployment-specific secret store for live mode

## Docker Deployment

Primary Docker command:

```bash
docker compose -f infra/docker/docker-compose.yml up --build
```

Notes:

- The compose file supports optional `.env` and `.env.local`
- The web container exposes `http://127.0.0.1:8000`
- `data/` and `logs/` are bind-mounted for artifact persistence
- Health checks are enabled
- Restart policy is enabled for the web service
- Log rotation is configured via the Docker `json-file` driver

Validate Docker configuration:

```bash
docker compose -f infra/docker/docker-compose.yml config
docker compose -f infra/docker/docker-compose.yml build
```

## Testing

Backend, frontend, smoke, and Docker verification are part of the project hardening workflow.

### Python

```bash
python -m compileall app.py main.py src tests
pytest -q
python scripts/preflight.py
python scripts/smoke_local.py --mode mock
python scripts/test_agent_capabilities.py --mode mock
```

### Frontend

```bash
cd frontend
npm run lint
npm run build
```

### Docker

```bash
docker compose -f infra/docker/docker-compose.yml config
docker compose -f infra/docker/docker-compose.yml build
```

## Security

- Provider secrets are not committed
- `.env`, `.env.local`, logs, runtime DB files, processed artifacts, and `node_modules` are ignored
- Example env files contain placeholders only
- Report and dashboard examples under `docs/examples/` are generated from demo data, not from secret-bearing environments
- CI includes secret scanning with Gitleaks
- If the repo ever contained historical secrets in earlier private work, rotate those keys before any public release

## Roadmap

- Queue-backed worker execution for concurrent runs
- Authentication and role-based access control
- Multi-tenant workspace separation
- Richer paid-media schema for CTR, CPC, and attribution depth
- Deeper market-intelligence ranking and source scoring
- Production observability with metrics and tracing
- Deployment hardening for public-facing pilot environments

## License

This project is licensed under the [MIT License](LICENSE).
