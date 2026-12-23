# Development and deployment

## Local development

Use a clean checkout and the [quick start](../README.md#quick-start) for the single-server app. Activate the Python environment in each shell. To work on the UI, run `python -m uvicorn app:app --reload --host 127.0.0.1 --port 8000` and `npm --prefix frontend run dev` in separate terminals. [Vite](../frontend/vite.config.js) proxies `/api` to port 8000. The [production fetch client](../frontend/src/api/api.js) uses same-origin paths.

| Change area | Start here |
|---|---|
| Web API, validation, readiness, streaming | [app.py](../app.py), [src/api](../src/api/), [request contracts](../src/core/schemas.py) |
| Batch run | [main.py](../main.py) → [CorePipelineService](../src/core/pipeline.py) |
| SQL and KPIs | [repository](../src/core/repository.py), [sales scope](../src/core/sql_scope.py), [metrics](../src/core/metrics.py) |
| Agent orchestration | [agents](../src/core/agents.py), [tools](../src/core/tool_registry.py), [gateway](../src/core/llm/gateway.py), [fallbacks](../src/core/fallbacks/) |
| Evidence and indexing | [runtime adapter](../src/rag/runtime_adapter.py), [service](../src/rag/service.py), [lifecycle](../src/rag/lifecycle.py), [sync](../src/rag/index_sync.py) |
| Pages and navigation | [RootRouter](../frontend/src/RootRouter.jsx), [workspace](../frontend/src/App.jsx), [layout](../frontend/src/layout/Layout.jsx), [pages](../frontend/src/pages/) |

## Configuration

[src/config.py](../src/config.py) loads `.env` and then `.env.local` with dotenv's default non-overwriting behavior. Process variables take priority, followed by values already set in `.env`. Start in the repository root. Use [.env.example](../.env.example) as a template and keep secrets out of Git.

| Variables | Effect |
|---|---|
| `DATA_DIR`, `CORE_DATABASE_URL`, `LOGS_DIR` | Default runtime root, explicit marketing SQLite path and log directory. A configured DB path overrides the default under `DATA_DIR`. Set both data variables when isolating a run. |
| `SQLITE_BUSY_TIMEOUT_MS`, `SQLITE_ENABLE_WAL` | [Repository connection settings](../src/core/repository.py). |
| `ENABLE_MOCK_LLM`, `DDGS_ENABLED` | Separate [model](../src/core/llm/gateway.py) and [web search](../src/core/search.py) controls. Use true and false respectively for local testing. |
| `LLM_PROVIDER_CHAIN`, `LLM_MAX_TOKENS`, `LLM_TIMEOUT_SECONDS`, `LLM_TTFT_TIMEOUT_SECONDS` | [Provider order](../src/core/llm/routing.py) and gateway budgets. An explicit chain can include `nvidia`, `groq`, `cerebras`, `openrouter` or `openrouter_secondary`. Configure model IDs for the chosen provider. |
| `NVIDIA_API_KEY` or `NVIDIA_NIM_API_KEY`, `GROQ_API_KEY`, `CEREBRAS_API_KEY`, `OPENROUTER_API_KEY` | Server-only credentials. An explicit chain takes precedence when it produces targets. Verify provider and model access before enabling live mode. |
| `RAG_V2_ENABLED` | Enables v2 query routing. [pipeline.json](../config/pipeline.json) sets `embedding_backend`, `embedding_model` and `embedding_allow_download`. Hash is the offline default. |
| `CORS_ALLOW_ORIGINS`, `ALLOWED_ORIGINS`, `RATE_LIMIT_ENABLED` | [Middleware](../app.py) prefers the first origin list. Limit access to trusted origins and keep rate limits enabled. |
| `SERVE_FRONTEND_DIST`, `REQUIRE_FRONTEND_DIST`, `ENABLE_VECTOR_HEALTHCHECK` | Serve the SPA from FastAPI, require the build for readiness, or request extra vector checks. |
| `VITE_API_BASE_URL`, `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` | Optional development API origin and optional browser executable for the workspace tests and screenshot tool. |

To run an isolated mock demo with the sample knowledge, use a fresh shell with the virtual environment active. The following POSIX example sets **both** data paths. In PowerShell use `$env:NAME = "value"`.

```bash
demo=$(mktemp -d)
export DATA_DIR="$demo/data" LOGS_DIR="$demo/logs"
export CORE_DATABASE_URL="$DATA_DIR/raw/marketing_intelligence.db"
export ENABLE_MOCK_LLM=true DDGS_ENABLED=false RAG_V2_ENABLED=true
python scripts/load_demo_data.py --if-missing
python -m src.rag.bootstrap --source-dir data/raw/marketing_content --output-dir "$DATA_DIR"
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

[Bootstrap](../src/rag/bootstrap.py) processes TXT and Markdown files, publishes them and rebuilds indexes. Use only approved inputs. For manual review use the [upload workflow](USER_GUIDE.md#review-a-document). To use `sentence_transformer`, provide the configured model in the local cache or explicitly permit download, then rebuild the matching index. Check the returned backend and collection. Hash fallback cannot query a semantic collection.

Check `GET /api/health` for mode and `GET /api/ready` for storage and build readiness. A degraded hybrid setup may have only one available index. Inspect `GET /api/knowledge/status` before interpreting a query. For a one-off job, initialize a separate data directory and run `python main.py` without a concurrent API writer.

## Extend a metric or prompt

1. Establish the underlying grain, units, denominator, missing fields and refusal behavior. Add a unique `knowledge_id` under `items` in [metrics.yaml](../config/knowledge/metrics.yaml). Connect relevant [formulas](../config/knowledge/formulas.yaml), [concepts](../config/knowledge/concepts.yaml), [decision rules](../config/knowledge/decision_rules.yaml) or [frameworks](../config/knowledge/frameworks.yaml). Check the [Pydantic schemas](../src/core/knowledge/schemas.py).
2. Map the ID in [MetricsTool](../src/core/metrics.py) using `_METRIC_KEY_MAP` or `_UNAVAILABLE_KEY_MAP` and implement deterministic arithmetic in `compute`. Handle empty inputs and zero denominators. Update [dashboard cards](../src/core/utils/dashboard_builder.py), [reports](../src/core/reporting.py) and the [abstention policy](../src/rag/abstention.py) as applicable. Add scoped and unsupported cases to [metric tests](../tests/unit/test_metrics_comprehensive.py).
3. For a prompt, edit [agents.yaml](../config/prompts/agents.yaml) or [router.yaml](../config/prompts/router.yaml). Keep IDs unique and bump `version`. [PromptRegistry](../src/core/prompts/registry.py) validates YAML and formats the user template with named variables. Supply every variable at the call site. Update [output schemas](../src/core/schemas_agents.py) and fallbacks together. Exercise [prompt](../tests/unit/test_prompt_registry.py) and [structured output](../tests/unit/test_structured_output.py) tests.

## Test and reproduce the benchmark

Use mock mode and disable web search. [Test setup](../tests/conftest.py) selects temporary writable paths before application imports. Install [development dependencies](../requirements-dev.txt) and a Playwright browser as described in [CONTRIBUTING](../CONTRIBUTING.md).

```bash
python -m compileall -q app.py main.py src tests
python -m pytest -q
npm --prefix frontend run lint
npm --prefix frontend run build
npm --prefix frontend run test:workspace
npm --prefix frontend run capture:docs
out=$(mktemp -d)
python -m src.rag.evaluation --embedding-backend hash --output-json "$out/results.json" --output-md "$out/results.md"
```

[Capture](../scripts/capture_docs.py) starts a loopback API in a temporary directory with seeded sales and two mock documents. [Playwright](../frontend/scripts/capture_docs_assets.mjs) starts a full SQL run, waits for completion and captures four 1440×900 PNGs. Review them before committing. [Evaluation](../src/rag/evaluation.py) uses temporary indexes. Specify both report paths because the CLI defaults point to tracked baseline files. Compare the same track, backend and [dataset](../benchmarks/rag/dataset.json) against the [latest measurement](RAG_EVALUATION.md).

## Backup and restore

Stop writers first. Use a fresh backup directory outside the source tree. The [reliability CLI](../src/rag/reliability.py) uses SQLite backup, copies files and writes a SHA-256 manifest. Missing inputs are skipped. Confirm the manifest contains every expected entry.

```bash
python -m src.rag.reliability backup --data-dir data --backup-dir ../marketing-snapshot --include-chroma
python -m src.rag.reliability restore --backup-dir ../marketing-snapshot --data-dir ../marketing-restored
python -m src.rag.reliability verify --data-dir ../marketing-restored
```

Restore only to an empty destination. Restore checks hashes first and can replace the target Chroma directory. Verify checks SQLite integrity and basic BM25 structure when present. Check the returned entries, index drift and a known query before switching over. Back up raw documents and `processed/` separately. Never run `init_db` or `load_demo_data.py --force` against an existing operational database. [Initialization](../src/init_db.py) deletes an existing target.

## Docker Compose

Use the [Compose instructions](../infra/README.md) in a dedicated checkout with an ignored `.env`. The stack mounts host `data/` and `logs/` and exposes host ports 80 and 8000. Restrict network access before starting it. The production override adjusts environment and restart behavior. Provide TLS, access control, off-host backups, monitoring and restore tests separately. See [known limitations](KNOWN_LIMITATIONS.md).

## Netlify frontend

Deploy FastAPI on a reachable HTTPS host and verify that its `/api/health` returns JSON. In Netlify, set the build-scoped `BACKEND_ORIGIN` variable to the FastAPI origin without a path. The Netlify build writes an `/api/*` proxy rule ahead of the React fallback. The browser can keep using the Netlify URL for both the interface and the API.

After the deploy, check `/api/health` on the Netlify site and open the KPI dashboard. An empty backend needs a completed analysis run before its KPI cards can display values.
