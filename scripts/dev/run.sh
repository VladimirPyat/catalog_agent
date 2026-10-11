#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$PROJECT_ROOT"
export PYTHONPATH="src:."
# Defaults match config/web.yaml; override without editing YAML:
#   WEB_HOST=127.0.0.1 WEB_PORT=8081 scripts/dev/run.sh
HOST="${WEB_HOST:-127.0.0.1}"
PORT="${WEB_PORT:-8080}"
uv run --locked uvicorn api.main:app --app-dir src --host "$HOST" --port "$PORT"
