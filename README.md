# Obsidian Intelligence System

## 1. What this project does

This project is an AI-assisted marketing intelligence MVP with:

- a FastAPI backend
- a React/Vite dashboard
- a multi-agent analysis pipeline
- deterministic KPI calculation from a demo SQLite dataset
- mock mode for zero-key local demos
- live mode with NVIDIA NIM and OpenRouter when keys are available

The goal is simple: clone the repo, run one setup command, start the stack, and validate the MVP in 5-10 minutes.

## 2. Requirements

- Python 3.11+
- Node.js 20+ and npm
- Docker Desktop or Docker Engine + Docker Compose plugin (optional, for container runs)

## 3. Quick Start - Mock Mode

Mock mode is the default path for a fresh clone. It does not require API keys.

### Windows PowerShell

```powershell
git clone <your-repo-url>
cd "01_AI Agent System for Marketing and Reporting Automation"
.\scripts\setup.ps1
.\scripts\dev.ps1
```

Smoke test:

```powershell
.\scripts\smoke.ps1
```

### Linux / macOS

```bash
git clone <your-repo-url>
cd "01_AI Agent System for Marketing and Reporting Automation"
chmod +x scripts/*.sh
./scripts/setup.sh
./scripts/dev.sh
```

Smoke test:

```bash
./scripts/smoke.sh
```

Default mock behavior:

- `ENABLE_MOCK_LLM=true`
- `DDGS_ENABLED=false`
- demo database auto-bootstraps if missing

## 4. Quick Start - Docker

Docker also defaults to mock mode when no local env file is present.

```powershell
docker compose -f infra/docker/docker-compose.yml up --build
```

Open:

- backend health: [http://127.0.0.1:8000/api/health](http://127.0.0.1:8000/api/health)

Optional worker run:

```powershell
docker compose -f infra/docker/docker-compose.yml --profile batch up --build ai-marketing-worker
```

## 5. Quick Start - Live NVIDIA / OpenRouter

Copy a template and add your own keys.

### Windows PowerShell

```powershell
Copy-Item production.env.example .env.local
notepad .env.local
```

### Linux / macOS

```bash
cp production.env.example .env.local
$EDITOR .env.local
```

Required live settings:

```env
ENABLE_MOCK_LLM=false
DDGS_ENABLED=true
NVIDIA_API_KEY=
OPENROUTER_API_KEY=
```

Then run:

```powershell
.\scripts\dev.ps1
```

or

```bash
./scripts/dev.sh
```

Live provider smoke:

```powershell
.\.venv\Scripts\python.exe scripts\smoke_live_providers.py --mode auto
```

## 6. Running tests

### Backend

```powershell
.\.venv\Scripts\python.exe -m compileall app.py main.py src tests
.\.venv\Scripts\python.exe -m pytest -q
```

### Frontend

```powershell
cd frontend
npm run lint
npm run build
```

### Preflight and local smoke

```powershell
.\.venv\Scripts\python.exe scripts\preflight.py
.\.venv\Scripts\python.exe scripts\smoke_local.py --mode mock
```

## 7. Troubleshooting

### Docker daemon not running

- Start Docker Desktop or your local Docker service.
- Re-run `docker version` and `docker compose version`.

### WSL docker-desktop stopped

- Open Docker Desktop and confirm the WSL integration is active.
- If needed, restart Docker Desktop and retry `docker compose`.

### Missing API key

- Use mock mode:
  - `ENABLE_MOCK_LLM=true`
  - `DDGS_ENABLED=false`
- Or add keys in `.env.local` for live mode.

### NVIDIA rate limit

- Lower concurrency by keeping one pipeline run at a time.
- Adjust `NVIDIA_RPM_LIMIT` in `.env.local`.
- Keep `ENABLE_LLM_REPORT_WRITER=false` for deterministic report generation.

### Frontend cannot connect to backend

- Confirm backend is reachable at `http://127.0.0.1:8000/api/health`.
- If needed, set `VITE_API_BASE_URL=http://127.0.0.1:8000`.

### Port already in use

- Backend default: `8000`
- Frontend default: `5173`
- Change ports in `scripts/dev.ps1`, `scripts/dev.sh`, or stop the conflicting process.

### npm install fail

- Confirm Node.js 20+ and npm are installed.
- Retry from `frontend/` with `npm ci`.

### Python dependency fail

- Confirm Python 3.11+.
- Recreate the virtual environment:

```powershell
Remove-Item -Recurse -Force .venv
.\scripts\setup.ps1
```

## 8. Architecture summary

- `app.py`: FastAPI control plane
- `main.py`: batch entrypoint
- `src/obsidian/pipeline.py`: orchestration, state, artifact generation
- `src/obsidian/repository.py`: database + report persistence
- `src/obsidian/metrics.py`: deterministic KPI computation
- `src/obsidian/agents.py`: agent prompts and recommendation generation
- `src/obsidian/reporting.py`: deterministic executive report composer
- `frontend/src`: dashboard UI

## 9. Deployment notes

- Mock mode is the safest default for demos and clean-clone verification.
- Live mode should use your own `.env.local` or deployment secret manager.
- The app auto-bootstraps demo data if the SQLite database is missing.
- Docker Compose mounts `data/` and `logs/` for persistent local artifacts.
- Container logging uses rotation with `max-size=10m` and `max-file=3`.
