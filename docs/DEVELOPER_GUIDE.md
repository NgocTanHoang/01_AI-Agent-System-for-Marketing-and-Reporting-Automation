# Developer Guide (`v1.0.0`)

## 1. Repository Layout
- `app.py`: FastAPI entrypoint, security/rate-limit/`X-Request-ID` middleware, REST/SSE endpoints, SPA static serving.
- `src/api/`: Modular routers (`knowledge_routes.py`, `runs_routes.py`, `settings_routes.py`, `security.py`).
- `src/core/`: Pipeline orchestration (`pipeline.py`), agents (`agents.py`, `router_agent.py`), LLM gateway (`llm/`), prompts (`prompts/`), deterministic metrics (`metrics.py`), tool registry (`tool_registry.py`), domain intelligence (`knowledge/`), SQLite repository (`repository.py`), redaction (`utils/redaction.py`).
- `src/rag/`: Ingestion (`parsers.py`, `processing.py`), sanitization (`sanitization.py`), Okapi BM25 (`bm25.py`), dense/hybrid retrieval (`dense_retriever.py`, `hybrid_retriever.py`), citations/abstention (`citations.py`, `abstention.py`), lifecycle & sync (`lifecycle_store.py`, `lifecycle.py`, `index_sync.py`), reliability CLI (`reliability.py`), runtime adapter (`runtime_adapter.py`).
- `src/observability/`: Rotating secret-redacted JSONL trace logger (`tracer.py`).
- `config/`: Runtime config (`pipeline.json`), YAML domain knowledge (`knowledge/*.yaml`), versioned prompts (`prompts/*.yaml`).
- `frontend/src/`: React 19 UI (`App.jsx`, `RootRouter.jsx`, `layout/Layout.jsx`, `pages/`, `components/`, `utils/sanitizeHtml.js`).
- `tests/` & `benchmarks/`: Unit, integration, security, 14-scenario UAT, RAG evaluation, and performance baseline scripts.

---

## 2. Extending Domain Knowledge & Prompts
- **Metrics / Frameworks / Decision Rules:** Add or update YAML entries in `config/knowledge/` (`metrics.yaml`, `formulas.yaml`, `frameworks.yaml`, `decision_rules.yaml`, `marketing_concepts.yaml`). `MarketingDomainIntelligenceLayer` loads them as Tier 1 authoritative context.
- **Prompts:** Edit versioned YAML templates in `config/prompts/` (e.g., `data_analyst.yaml`, `router.yaml`) and bump the `version` field; `PromptRegistry` validates required variables automatically.

---

## 3. Running Tests, Linting & Benchmarks
```powershell
# Python syntax/bytecode compile
.\venv\Scripts\python.exe -m compileall -q app.py main.py src tests benchmarks

# Full pytest suite (unit, integration, security, observability, release-readiness, 14 UATs)
.\venv\Scripts\python.exe -m pytest -q

# Frontend lint & production build
Push-Location frontend
npm run lint
npm run build
Pop-Location

# Performance baseline profiling (isolated tmp_path)
.\venv\Scripts\python.exe benchmarks/performance/run_baseline.py
```
