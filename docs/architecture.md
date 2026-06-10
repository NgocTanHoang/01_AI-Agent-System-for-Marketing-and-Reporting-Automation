# Architecture

## System Overview

Obsidian Intelligence is a production-style AI marketing intelligence MVP with four core layers:

1. **Data layer**: a SQLite database with synthetic but structured commercial data for products, campaigns, sentiment, and sales performance.
2. **Orchestration layer**: a Python pipeline that computes deterministic KPIs, runs multi-agent analysis, persists artifacts, and exposes status/log streams.
3. **Application layer**: a FastAPI service that serves health, pipeline, dashboard, report, and SSE endpoints.
4. **Presentation layer**: a React dashboard that visualizes KPI cards, charts, agent runs, market signals, and executive reports.

## High-Level Diagram

```mermaid
flowchart LR
    DB[(SQLite Demo DB)] --> Metrics["MetricsTool\nDeterministic KPI engine"]
    DB --> Repo["DatabaseTool\nSnapshot and artifact repository"]
    Repo --> Pipeline["ObsidianPipelineService\nRun orchestration"]
    Metrics --> Pipeline
    Search["DDGSSearchTool\nMarket signal retrieval"] --> Pipeline
    Router["ModelRouterTool\nNVIDIA NIM / OpenRouter / mock fallback"] --> Agents["Multi-agent system"]
    Pipeline --> Agents
    Agents --> Reporting["ReportExportTool\nExecutive report formatter"]
    Reporting --> Repo
    Pipeline --> API["FastAPI API + SSE"]
    Repo --> API
    API --> UI["React dashboard"]
    Repo --> Files["Markdown reports\nDashboard JSON\nAgent log JSON"]
```

## Pipeline Flow

```mermaid
sequenceDiagram
    participant UI as React Dashboard
    participant API as FastAPI
    participant Pipe as Pipeline Service
    participant Repo as DatabaseTool
    participant Search as DDGSSearchTool
    participant Router as ModelRouterTool
    participant Report as ReportExportTool

    UI->>API: POST /api/run-pipeline
    API->>Pipe: run_pipeline_async()
    Pipe->>Repo: load_snapshot()
    Pipe->>Pipe: compute deterministic KPIs
    Pipe->>Search: optional DDGS search
    Pipe->>Router: Data Analyst Agent
    Pipe->>Router: Market Research Agent
    Pipe->>Router: Campaign Performance Agent
    Pipe->>Router: Product Strategy Agent
    Pipe->>Router: Insight Synthesizer Agent
    Pipe->>Report: build executive report
    Pipe->>Repo: persist dashboard, logs, markdown report
    API-->>UI: status/log SSE + dashboard/report APIs
```

## Backend Components

### FastAPI service
- Exposes health, pipeline, report, dashboard, and run-history endpoints.
- Streams pipeline status and agent logs through SSE endpoints.
- Bootstraps the demo database automatically when the DB file is missing.

### ObsidianPipelineService
- Owns run lifecycle, pipeline state, and artifact persistence.
- Restores the latest persisted run state on startup so the dashboard remains populated after process restarts.
- Supports deterministic report export and provider-backed agent execution.

### Multi-Agent system
- **Data Analyst Agent**: converts KPI output into concise business diagnostics.
- **Market Research Agent**: summarizes live DDGS market signals when available.
- **Campaign Performance Agent**: evaluates budget efficiency and ROI discipline.
- **Product Strategy Agent**: identifies hero SKUs, remediation SKUs, and portfolio actions.
- **Insight Synthesizer Agent**: consolidates the highest-confidence actions.
- **Report Writer Agent**: defaults to deterministic report export for stable production-style output.

## Tooling Layer

- **DatabaseTool**: loads the database snapshot and persists run artifacts.
- **MetricsTool**: computes revenue, profit, ROAS, ROI, conversion rate, and supporting metrics deterministically.
- **DDGSSearchTool**: retrieves external market signals with graceful fallback when search is unavailable.
- **ModelRouterTool**: routes to NVIDIA NIM, OpenRouter, or deterministic mock mode.
- **ReportExportTool**: enforces the executive report contract and renders the markdown artifact.
- **ChartDataBuilderTool equivalent**: chart payloads are assembled inside the pipeline from deterministic KPI output.

## Frontend Architecture

- **Layout**: loads shared dashboard state, run history, logs, and active report.
- **Overview**: executive summary view with KPI cards, strategic highlights, recommendations, and run history.
- **Analytics**: chart-centric performance diagnostics.
- **Agent Runs**: agent status, persisted run timeline, and execution log stream.
- **Market Signals**: research summary and recommendation engine output.
- **Reports**: executive report list and rendered preview.

## Persistence Model

Artifacts are stored under `data/processed/`:

- `Obsidian_Intelligence_Report_<run_id>_<timestamp>.md`
- `obsidian_runs/<run_id>_dashboard.json`
- `obsidian_runs/<run_id>_agent_logs.json`

This keeps the dashboard reproducible without requiring a long-running in-memory process.

## Deployment Shape

- **Local dev**: backend on FastAPI + frontend on Vite.
- **Docker**: single web container with mounted `data/` and `logs/`.
- **Modes**:
  - **Mock mode** for deterministic local demos without provider keys.
  - **Live mode** for NVIDIA NIM / OpenRouter execution with DDGS market research.

## Current Production Gaps

The project is MVP-grade and portfolio-ready, but not yet a full SaaS platform. The main remaining gaps are:

- authentication and authorization
- job queue / worker separation for multi-run concurrency
- stronger observability stack beyond logs and SSE
- more complete paid-media schema for CTR/CPC and deeper attribution
- multi-tenant tenancy, quotas, and billing primitives

## Full Documentation

For a code-aligned system dossier that covers schema, agents, flows, models, database, API, frontend, use cases, sequence diagrams, and current implementation gaps, see [docs/system_documentation.md](system_documentation.md).
