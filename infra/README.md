# Infrastructure

Run commands from the repository root. In a fresh checkout create an ignored `.env` from [.env.example](../.env.example) only if one does not exist. Use container-compatible paths, mock mode and a dedicated writable `data/` and `logs/`. These bind mounts expose the host directories directly to the services.

| Compose service | Purpose | Definition |
|---|---|---|
| `backend` | FastAPI and Uvicorn on port 8000. Readiness uses `/api/ready`. | [Backend image](docker/Dockerfile.backend), [health check](healthcheck.py) |
| `frontend` | Nginx on port 80 serves the Vite build and proxies `/api/` to `backend:8000` with buffering disabled for SSE. | [Frontend image](docker/Dockerfile.frontend), [Nginx](docker/nginx.conf) |
| `worker` | Optional one-off `python main.py` process in the `batch` profile. | [Worker image](docker/Dockerfile.worker), [CLI](../main.py) |

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml --profile batch config --services
docker compose --env-file .env -f infra/docker/docker-compose.yml up --build backend frontend
```

Stop the services before running a batch against the same storage. Ensure the marketing DB exists first.

```bash
docker compose --env-file .env -f infra/docker/docker-compose.yml --profile batch run --rm worker
```

The [Makefile](../Makefile) wraps the [base stack](docker/docker-compose.yml) with `make run` and `make run-worker`. `make run-dev` adds [source mounts and reload](docker/docker-compose.dev.yml). `make run-prod` adds the [production override](docker/docker-compose.prod.yml). Build changed images first. `make logs` and `make shell` target `backend`.

Neither profile adds authentication. Keep both published ports private. See the [operations guide](../docs/DEVELOPER_AND_DEPLOYMENT_GUIDE.md) for configuration, backup and restore.

## CI images

The CI/CD workflow publishes web and worker images to GitHub Container Registry after tests and Docker builds pass on the main branch. Each image has a latest tag and a commit SHA tag. Package access follows its GitHub visibility settings.

- `ghcr.io/ngoctanhoang/ai-marketing-agent-web`
- `ghcr.io/ngoctanhoang/ai-marketing-agent-worker`
