#!/bin/bash

# Production deployment script for AI Marketing Intelligence Platform

# Exit on any error
set -e

echo "Starting production deployment of AI Marketing Intelligence Platform..."

# Check if running as root (optional security check)
if [ "$EUID" -eq 0 ]; then
    echo "Warning: Running as root. Consider using a non-root user for production."
fi

# Create necessary directories
mkdir -p data/raw/marketing_content data/processed logs

echo "Starting production services..."
docker compose --env-file .env -f infra/docker/docker-compose.yml -f infra/docker/docker-compose.prod.yml up -d --build backend frontend

echo "AI Marketing Intelligence Platform is now running in production mode!"
echo "Inspect the services with: docker compose --env-file .env -f infra/docker/docker-compose.yml -f infra/docker/docker-compose.prod.yml logs -f"
