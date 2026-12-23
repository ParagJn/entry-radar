#!/usr/bin/env bash
# Starts Entry Radar: FastAPI backend on :8110 and the Vite dev server on :5310
set -euo pipefail

cd "$(dirname "$0")"

VENV=".venv"
if [ ! -f "$VENV/bin/activate" ]; then
  echo "Python venv not found at $VENV" >&2
  exit 1
fi
# shellcheck disable=SC1091
source "$VENV/bin/activate"

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example - add your IBM ICA key to it (optional), then re-run." >&2
  exit 1
fi

mkdir -p data

pip install -q -r backend/requirements.txt

if [ ! -d frontend/node_modules ]; then
  npm install --prefix frontend
fi

(cd backend && exec uvicorn app.main:app --host 127.0.0.1 --port 8110 --reload) &
BACKEND_PID=$!
trap 'kill "$BACKEND_PID" 2>/dev/null || true' EXIT INT TERM

echo "Entry Radar backend:  http://127.0.0.1:8110  (docs: /docs)"
echo "Entry Radar app:      http://localhost:5310"
npm --prefix frontend run dev -- --port 5310 --strictPort
