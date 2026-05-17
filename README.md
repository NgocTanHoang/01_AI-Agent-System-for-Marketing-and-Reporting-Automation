# Obsidian Intelligence System

## Overview

Obsidian Intelligence is a production-style AI marketing intelligence MVP that combines deterministic KPI computation, multi-agent analysis, market-signal research, and executive report generation.

The project is designed for three use cases:

- **portfolio showcase** for AI systems, product engineering, and production readiness
- **deployable internal demo** that runs in mock mode without provider keys
- **pilot-style intelligence workflow** that can switch to live NVIDIA NIM / OpenRouter execution

Core value:

- transform raw sales, campaign, sentiment, and portfolio data into an executive-ready intelligence workflow
- preserve deterministic business metrics while using agents for narrative synthesis and strategy generation
- expose the full workflow through a modern dashboard, persisted artifacts, Docker, and smoke-testable scripts

## Key Features

- AI multi-agent orchestration for analytics, research, strategy, synthesis, and reporting
- deterministic KPI engine for revenue, profit, ROAS, ROI, conversion rate, and supporting charts
- live market research with DDGS when enabled
- strategic recommendation generation with audience, channel, budget, KPI target, risk, confidence, and action items
- interactive dashboard with KPI cards, charts, run history, market signals, and rendered reports
- executive report generation with SWOT, strategic insights, and next actions
- model routing and fallback across NVIDIA NIM, OpenRouter, and deterministic mock mode
- Docker support with healthcheck, mounted data/logs, and restart policy
- mock mode and live mode for development, demos, and provider-backed runs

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

![Executive report preview](docs/screenshots/reports-page.png)

Additional UI captures are available under `docs/screenshots/`.

## Architecture

A full architecture document is available at [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

High-level structure:

- **backend**: FastAPI API, health endpoints, run endpoints, report endpoints, and SSE streams
- **frontend**: React + Vite dashboard for analytics, recommendations, run history, and report preview
- **agents**: six focused agents for analytics, research, campaign performance, product strategy, synthesis, and reporting
- **tools**: deterministic KPI, repository, search, routing, and report-export tooling
- **orchestrator**: `ObsidianPipelineService` controls run lifecycle, state restoration, and artifact persistence
- **model router**: NVIDIA NIM primary path, OpenRouter fallback path, deterministic mock mode
- **reporting engine**: deterministic markdown exporter with contract checks and executive structure

## Multi-Agent System

The system uses six agents with fixed responsibilities:

1. **Data Analyst Agent**
   - summarizes deterministic business metrics
   - highlights revenue, unit, profit, and efficiency outcomes

2. **Market Research Agent**
   - retrieves and summarizes live market signals through DDGS when enabled
   - degrades gracefully in mock mode or search-failure scenarios

3. **Campaign Performance Agent**
   - evaluates ROI discipline, budget efficiency, and underperforming campaigns

4. **Product Strategy Agent**
   - identifies hero SKUs, remediation SKUs, and portfolio allocation actions

5. **Insight Synthesizer Agent**
   - merges KPI, campaign, product, and market context into a concise strategic view

6. **Report Writer Agent**
   - defaults to deterministic report export for stable, portfolio-grade output
   - can be switched to LLM-backed report writing if desired

Workflow summary:

1. load DB snapshot
2. compute deterministic KPIs
3. retrieve market signals
4. run agents in sequence
5. generate recommendations
6. export dashboard and report artifacts
7. surface results in API, SSE, and dashboard UI

## Tooling Layer

- **DatabaseTool**
  - validates the SQLite schema
  - loads snapshot data
  - persists dashboard JSON, agent logs, and markdown reports

- **MetricsTool**
  - computes deterministic business KPIs
  - ensures the LLM never invents core numeric results

- **DDGSSearchTool**
  - retrieves external market signals
  - falls back safely when retrieval is unavailable

- **ModelRouterTool**
  - routes requests across NVIDIA NIM, OpenRouter, and deterministic mock mode
  - preserves a stable response contract

- **ReportExportTool**
  - enforces executive report structure
  - adds SWOT, confidence, strategic recommendations, and next actions

- **ChartDataBuilderTool equivalent**
  - chart payloads are built from deterministic KPI output inside the pipeline service

## Dashboard & Analytics

The dashboard is organized into five views:

- **Overview**
  - KPI cards
  - strategic highlights
  - priority recommendation
  - latest report preview
  - recent run history

- **Analytics**
  - revenue, campaign, product, and channel charts
  - deterministic visual diagnostics for executive review

- **Agent Runs**
  - per-agent summary cards
  - persisted run timeline
  - execution log stream

- **Market Signals**
  - market-signal snapshot
  - recommendation engine output

- **Reports**
  - report list
  - rendered executive markdown preview

## Reports

Generated reports include:

- executive summary
- data sources
- campaign performance overview
- product performance analysis
- market and technology signals
- key chart interpretation
- strategic insights
- SWOT
- recommended campaigns
- product focus plan
- risks and limitations
- next actions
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

#### Dev run

```powershell
.\scripts\dev.ps1
```

#### Smoke test

```powershell
.\scripts\smoke.ps1
```

#### Docker

```powershell
docker compose -f infra/docker/docker-compose.yml up --build
```

### bash

#### Setup

```bash
./scripts/setup.sh
```

#### Dev run

```bash
./scripts/dev.sh
```

#### Smoke test

```bash
./scripts/smoke.sh
```

#### Docker

```bash
docker compose -f infra/docker/docker-compose.yml up --build
```

## Environment Variables

### Mock mode default

Use mock mode when you want a full local demo without provider keys.

```env
ENABLE_MOCK_LLM=true
ENABLE_LLM_REPORT_WRITER=false
DDGS_ENABLED=false
```

### Live mode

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

- copy `.env.local.example` to `.env.local` for mock mode
- copy `production.env.example` to `.env` or a deployment-specific secret store for live mode

## Docker Deployment

Primary Docker command:

```bash
docker compose -f infra/docker/docker-compose.yml up --build
```

Notes:

- the compose file supports optional `.env` and `.env.local`
- the web container exposes `http://127.0.0.1:8000`
- `data/` and `logs/` are bind-mounted for artifact persistence
- healthchecks are enabled
- restart policy is enabled for the web service
- log rotation is configured via the Docker `json-file` driver

Validate Docker configuration:

```bash
docker compose -f infra/docker/docker-compose.yml config
docker compose -f infra/docker/docker-compose.yml build
```

## Testing

Backend, frontend, smoke, and Docker verification were all part of the project hardening process.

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

- provider secrets are not committed
- `.env`, `.env.local`, logs, runtime DB files, processed artifacts, and `node_modules` are ignored
- example env files contain placeholders only
- report and dashboard examples under `docs/examples/` are generated from demo data, not from secret-bearing environments
- if the repo ever contained historical secrets in earlier private work, rotate those keys before any public release

## Roadmap

- queue-backed worker execution for concurrent runs
- authentication and role-based access control
- multi-tenant workspace separation
- richer paid-media schema for CTR, CPC, and attribution depth
- deeper market-intelligence ranking and source scoring
- production observability with metrics and tracing
- deployment hardening for public-facing pilot environments

## License

This repository does not currently include a license file. Add a project license before making the repository public.
