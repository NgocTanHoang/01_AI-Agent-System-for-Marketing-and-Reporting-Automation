# AI Marketing Intelligence Platform

![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB)
![React 19](https://img.shields.io/badge/React-19-087EA4)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
[![MIT license](https://img.shields.io/badge/License-MIT-365B46)](LICENSE)

Ask a question about smartphone sales, inspect the underlying evidence and export an executive report. The platform combines deterministic SQL-backed KPIs with optional document retrieval. A local mock mode lets teams explore the workflow on synthetic retail data without a provider key.

![Business workspace with four example analysis tasks and a recent run](docs/assets/workspace_business.png)

## What you can do

| Marketing teams | AI engineers and administrators |
|---|---|
| [Ask questions](frontend/src/App.jsx) about revenue, average selling price and campaign performance. | [Route requests](src/core/router_agent.py) to SQL, knowledge retrieval or both. Inspect agent logs and source evidence. |
| [Explore KPI cards and charts](frontend/src/pages/Overview.jsx) with distinct labels for measured values, proxies and unavailable metrics. | [Review and publish knowledge](src/api/knowledge_routes.py), inspect versions and rebuild Chroma and BM25 indexes. |
| [Preview, pin and export reports](frontend/src/pages/Reports.jsx) as Markdown or use the browser print dialog. | [Evaluate retrieval](src/rag/evaluation.py), [validate citations](src/rag/citations.py) and [inspect abstention decisions](src/rag/abstention.py). |

| [Executive dashboard](docs/assets/executive_dashboard.png) | [Report library](docs/assets/executive_reports.png) |
|---|---|
| ![Sales KPIs and regional and channel charts](docs/assets/executive_dashboard.png) | ![Markdown report and export controls](docs/assets/executive_reports.png) |

<details>
<summary>Knowledge administration · two mock documents and synchronized indexes</summary>

![Review and publish documents in the knowledge library](docs/assets/admin_knowledge.png)

</details>

The [capture script](scripts/capture_docs.py) uses an isolated mock server and the actual built UI. The interface is in Vietnamese. [User guide](docs/USER_GUIDE.md) · [Feature and endpoint matrix](docs/ARCHITECTURE.md#core-feature-matrix)

## Architecture

```mermaid
flowchart LR
    UI["React workspace"] -->|REST| API["FastAPI"]
    API -->|Status and log events| UI
    API --> P["CorePipelineService"]
    CLI["Batch CLI"] --> P
    P --> Q["Router"]
    Q --> S["SQLite sales and KPIs"]
    Q --> K["Optional RAG v2"]
    K --> D["Registry, Chroma and BM25"]
    D --> E["Citations and abstention"]
    E --> A["Selected analysis agents"]
    S --> A
    A --> O["Markdown, dashboard and run history"]
    O --> API
```

[FastAPI](app.py) and the [batch CLI](main.py) share a [Python service](src/core/pipeline.py). The router selects evidence. A full strategy run can execute five specialists in parallel, followed by an insight synthesizer. Simple lookups take a shorter path. [Architecture and ER diagrams](docs/ARCHITECTURE.md) explain the branches, the three SQLite databases and how evidence reaches the UI.

| Layer | Implementation |
|---|---|
| Web | [React 19, Vite, Tailwind CSS, Chart.js, Marked](frontend/package.json) |
| Server | [FastAPI and Uvicorn](requirements-web.txt), [Pydantic and PyYAML](requirements-core.txt), [server-sent events](app.py) |
| Analytics | [SQLite](src/core/repository.py), [Python KPI calculations](src/core/metrics.py), [versioned prompts](src/core/prompts/registry.py) |
| Retrieval | [ChromaDB](src/rag/dense_retriever.py), [BM25](src/rag/bm25.py), [reciprocal rank fusion](src/rag/hybrid_retriever.py) |
| Operations | [Pytest](tests/), [Playwright](frontend/tests/workspace.test.mjs), [Docker Compose and Nginx](infra/README.md) |

## Quick start

Use Python 3.11 and Node.js 22.14 or a compatible version. Start from a fresh checkout with no operational data. Run commands from its root.

```bash
python -m venv venv
source venv/bin/activate
python -m pip install -r requirements-web.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

On Windows, activate with `.\venv\Scripts\Activate.ps1` instead of `source`. Copy [.env.example](.env.example) to `.env` **only if absent**. Keep `ENABLE_MOCK_LLM=true`, `DDGS_ENABLED=false` and `RAG_V2_ENABLED=false` for the initial SQL demo.

```bash
python scripts/load_demo_data.py --if-missing
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open [the workspace](http://127.0.0.1:8000/) and choose **SQL Metrics**. Try “Doanh thu và ASP tại Đông Nam Bộ trong quý 1 năm 2026 là bao nhiêu?” Open the dashboard after completion. [Readiness](http://127.0.0.1:8000/api/ready) reports storage and frontend availability.

**Enable RAG v2.** Stop the server. In a clean demo checkout, run `python -m src.rag.bootstrap --source-dir data/raw/marketing_content` to publish the bundled sample documents. Set `RAG_V2_ENABLED=true` and restart. Confirm publication and sync in **Kho tri thức**. Use the [isolated setup](docs/DEVELOPER_AND_DEPLOYMENT_GUIDE.md#configuration) when a checkout already holds data.

**Use a live provider.** In a private environment set `ENABLE_MOCK_LLM=false`, choose a provider such as `LLM_PROVIDER_CHAIN=openrouter` and supply `OPENROUTER_API_KEY` and an accessible `OPENROUTER_MODEL_PRIMARY` through server-side configuration. Restart, inspect readiness and verify an approved sample request. [Routing](src/core/llm/routing.py) also supports NVIDIA, Groq and Cerebras. Provider calls can incur charges and transmit context. Web search has its own switch.

> **Deployment boundary** — The API has no built-in authentication or tenant separation. Keep it private. Review [security](SECURITY.md) and [limitations](docs/KNOWN_LIMITATIONS.md) before connecting business data.

## Verification

Measured on 12 December 2026 with Python 3.11.9, Node.js 22.14.0, mock LLM and web search disabled. No live provider was tested.

| Check | Result |
|---|---|
| Python compile and [test suite](tests/) | Passed · 217 tests |
| Frontend lint and production build | Passed · Vite warned about bundle size |
| [Workspace tests](frontend/tests/workspace.test.mjs) | 3 passed · timestamp regression and fixture-backed browser checks at three viewport sizes |
| [Screenshot run](frontend/scripts/capture_docs_assets.mjs) | 4 real application views at 1440×900 |

[Offline RAG evaluation](docs/RAG_EVALUATION.md) used hash embeddings, 15 published sources and 42 indexed chunks. Track B evaluated the [routed service](src/rag/service.py) on [74 questions](benchmarks/rag/dataset.json), with 56 answerable and 18 unanswerable. Source alignment measures the fraction of valid citations on answerable questions that match expected sources.

| Track B | Recall@5 | nDCG@5 | Source alignment | Unsafe answer rate | False abstention rate |
|---|---:|---:|---:|---:|---:|
| Dense | 0.9315 | 0.8910 | 91.36% | 0/18 | 0/56 |
| BM25 | 0.9315 | 0.9115 | 87.36% | 0/18 | 2/56 |
| Hybrid | 0.9315 | 0.9042 | 88.10% | 0/18 | 2/56 |

The benchmark measures retrieval and evidence decisions on a fixed dataset. It does not measure live report accuracy or guarantee safe answers on unseen questions.

## Documentation

- [All documentation and historical reports](docs/README.md)
- [Architecture, workflows and schemas](docs/ARCHITECTURE.md) · [User guide](docs/USER_GUIDE.md)
- [Development, benchmarks and recovery](docs/DEVELOPER_AND_DEPLOYMENT_GUIDE.md) · [Infrastructure](infra/README.md)
- [Known limitations](docs/KNOWN_LIMITATIONS.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
- [API reference](docs/API.md)
