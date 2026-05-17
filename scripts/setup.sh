#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "python3 was not found in PATH." >&2
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  "$PYTHON_BIN" -m venv .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt

if [ ! -f ".env" ] && [ ! -f ".env.local" ]; then
  cp .env.local.example .env.local
fi

.venv/bin/python scripts/load_demo_data.py --if-missing

(
  cd frontend
  npm ci
)

echo "Setup complete."
echo "Use ./scripts/dev.sh to start backend and frontend."
