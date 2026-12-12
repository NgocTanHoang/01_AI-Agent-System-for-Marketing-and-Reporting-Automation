# Makefile for AI Marketing Agent System

.PHONY: help build run run-worker run-dev run-prod test clean logs shell

# Default target
help:
	@echo "AI Marketing Agent System - Makefile Commands"
	@echo "=========================================="
	@echo "build       - Build Docker images"
	@echo "run         - Run the FastAPI web service in docker"
	@echo "run-worker  - Run the batch pipeline worker once in docker"
	@echo "run-dev     - Run the web service in development mode"
	@echo "run-prod    - Run the production profile in detached mode"
	@echo "test        - Run backend tests locally"
	@echo "clean       - Clean up docker containers and images"
	@echo "logs        - View web service logs"
	@echo "shell       - Get shell access to the web container"

build:
	docker compose -f infra/docker/docker-compose.yml build

run:
	docker compose -f infra/docker/docker-compose.yml up backend frontend

run-worker:
	docker compose -f infra/docker/docker-compose.yml --profile batch run --rm worker

run-dev:
	docker compose -f infra/docker/docker-compose.yml -f infra/docker/docker-compose.dev.yml up backend frontend

run-prod:
	docker compose -f infra/docker/docker-compose.yml -f infra/docker/docker-compose.prod.yml up -d backend frontend

test:
	python -m pytest tests -q

clean:
	docker compose -f infra/docker/docker-compose.yml down --remove-orphans --rmi local
	docker image prune -f

logs:
	docker compose -f infra/docker/docker-compose.yml logs -f backend

shell:
	docker compose -f infra/docker/docker-compose.yml exec backend /bin/bash
