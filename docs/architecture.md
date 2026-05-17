# Architecture

## System Overview

The project is a production-style AI marketing intelligence MVP built around a
deterministic commercial data layer, a multi-agent orchestration service, and a
React analytics dashboard.

Core runtime flow:

1. SQLite demo data is loaded through the repository and metrics layers.
2. The pipeline computes deterministic KPIs before any model call is made.
3. Market research and strategic synthesis agents enrich those KPIs with
   external signals or deterministic mock responses.
4. The reporting engine writes a grounded executive report artifact.
5. FastAPI serves dashboard APIs, run state, reports, and SSE streams.
6. React renders KPI cards, charts, recommendations, run history, and reports.

## Backend Layers

- `app.py` exposes REST and SSE endpoints for health checks, pipeline control,
  dashboard data, reports, logs, and run history.
- `src/obsidian/pipeline.py` owns pipeline lifecycle, status persistence,
  agent orchestration, and graceful fallback behavior.
- `src/obsidian/repository.py` and `src/obsidian/metrics.py` provide the
  deterministic data access and KPI calculation layer.
- `src/obsidian/reporting.py` exports executive-grade Markdown reports from
  validated structured outputs.

## Agent and Tooling Layers

The pipeline uses clearly separated agent roles:

- Data Analyst Agent
- Market Research Agent
- Campaign Performance Agent
- Product Strategy Agent
- Insight Synthesizer Agent
- Report Writer Agent

Supporting tools and helpers include:

- database access and snapshot loading
- deterministic KPI and trend calculations
- SQL and capability-evaluation helpers
- DDGS-backed market research with graceful fallback
- model routing across mock, NVIDIA NIM, and OpenRouter modes
- chart-spec generation for the dashboard frontend

## Frontend Architecture

- `frontend/src/layout/Layout.jsx` provides application shell, route handling,
  status display, and live SSE subscriptions.
- `frontend/src/pages/Overview.jsx`, `Analytics.jsx`, `Research.jsx`,
  `Agents.jsx`, and `Reports.jsx` present the executive workflow:
  monitor -> analyze -> review recommendations -> inspect report artifacts.
- `frontend/src/components/ChartPanel.jsx` is the shared Chart.js rendering
  wrapper used by dashboard analytics views.

## Runtime Modes

- Mock mode: deterministic, no API keys required, suitable for quick demos,
  smoke tests, CI, and capability evaluation.
- Live mode: routes model calls through NVIDIA NIM or OpenRouter and enables
  live DDGS market-signal enrichment.

## Deployment Shape

- Local development: PowerShell or shell scripts under `scripts/`
- Docker deployment: compose stack under `infra/docker/`
- Verification: pytest, frontend lint/build, smoke scripts, and agent
  capability scripts
