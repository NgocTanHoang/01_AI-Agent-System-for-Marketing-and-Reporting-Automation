# Deployment & Operations Guide (`v1.0.0`)

## 1. Single-Server Production Deployment (Option A)

### Step 1 — Environment Setup
```powershell
Copy-Item .env.example .env
```
Edit `.env` for your target mode:
- **Safe Mock Mode:** `ENABLE_MOCK_LLM=true`, `RAG_V2_ENABLED=false`
- **Live LLM Mode:** Set `ENABLE_MOCK_LLM=false` and configure at least one provider key (`NVIDIA_API_KEY`, `NVIDIA_NIM_API_KEY`, `OPENROUTER_API_KEY`, or `GROQ_API_KEY`).

Validate environment readiness at any time:
```powershell
.\venv\Scripts\python.exe -c "import json; from src.config import validate_runtime_environment; print(json.dumps(validate_runtime_environment(), indent=2))"
```

### Step 2 — Build Frontend Static Bundle
```powershell
Push-Location frontend
npm run build
Pop-Location
```
This outputs `frontend/dist/`, which FastAPI (`app.py`) automatically serves when `SERVE_FRONTEND_DIST=true` (default).

### Step 3 — Start Server & Verify Readiness
```powershell
.\venv\Scripts\uvicorn.exe app:app --host 127.0.0.1 --port 8000
```
Check health & readiness:
- `GET http://127.0.0.1:8000/api/health`
- `GET http://127.0.0.1:8000/api/ready` (`200 OK` when SQLite databases and schema are valid; `503` otherwise)

---

## 2. Opt-In Activation of RAG v2 (`rag_v2_enabled`)
By default, `config/pipeline.json` keeps `retrieval.rag_v2_enabled = false` so legacy `brand_knowledge` (43 items) remains untouched.

To enable RAG v2 safely:
1. **Bootstrap the lifecycle store and BM25/Dense v2 indexes:**
   ```powershell
   .\venv\Scripts\python.exe -m src.rag.bootstrap
   ```
2. **Enable the feature flag:**
   - Either toggle **RAG v2 Feature Flag** in the Web UI (`/dashboard/settings`), or set `RAG_V2_ENABLED=true` in `.env` / `"rag_v2_enabled": true` in `config/pipeline.json`.
3. **Verify:** Call `GET /api/knowledge/status` or `GET /api/ready` and confirm `lifecycle_db_exists: true` and `bm25_index_exists: true`.

---

## 3. Backup, Verification & Restore CLI (`src/rag/reliability.py`)

### Create a Checksummed Backup
```powershell
.\venv\Scripts\python.exe -m src.rag.reliability backup --backup-dir backups\snap_20261203 --data-dir data --include-chroma
```
### Verify Storage Integrity (`PRAGMA integrity_check` + BM25 fingerprint)
```powershell
.\venv\Scripts\python.exe -m src.rag.reliability verify --data-dir data
```
### Restore from Backup (SHA-256 pre-verified)
```powershell
.\venv\Scripts\python.exe -m src.rag.reliability restore --backup-dir backups\snap_20261203 --data-dir data
```

---

## 4. One-Step Rollback Procedure
If any issue occurs after enabling RAG v2 or updating knowledge:
1. Disable RAG v2 immediately via `/dashboard/settings` or set `"rag_v2_enabled": false` in `config/pipeline.json` (reverts instantly to `rag_v1` + deterministic SQL/Metrics).
2. If database recovery is needed, run `python -m src.rag.reliability restore --backup-dir <snapshot> --data-dir data`.
