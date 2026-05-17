# Deployment Guide

## Mock Mode

Mock mode is the default path for local demos and capability tests.

Environment values:

```env
ENABLE_MOCK_LLM=true
ENABLE_LLM_REPORT_WRITER=false
DDGS_ENABLED=false
```

Recommended commands:

### PowerShell

```powershell
.\scripts\setup.ps1
.\scripts\dev.ps1
.\scripts\smoke.ps1
python scripts/test_agent_capabilities.py --mode mock
```

### bash

```bash
./scripts/setup.sh
./scripts/dev.sh
./scripts/smoke.sh
python scripts/test_agent_capabilities.py --mode mock
```

## Live Mode

Enable live mode when NVIDIA or OpenRouter credentials are available.

```env
ENABLE_MOCK_LLM=false
ENABLE_LLM_REPORT_WRITER=false
DDGS_ENABLED=true
NVIDIA_API_KEY=
OPENROUTER_API_KEY=
MODEL_PROVIDER=auto
```

## Docker

Run the project with Docker Compose:

```bash
docker compose -f infra/docker/docker-compose.yml up --build
```

The container exposes the FastAPI service on port `8000`, keeps `data/` and `logs/` mounted, and uses a built-in healthcheck.

## Capability Evaluation

The capability evaluation runner verifies four focused capabilities:

- safe SQL generation
- deterministic data analysis
- chart spec generation
- document reading and evidence-based answers

Run it with:

```bash
python scripts/test_agent_capabilities.py --mode mock
```
