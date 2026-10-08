#!/usr/bin/env bash
# Offline tests (live LLM tests are deselected by pyproject addopts).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$PROJECT_ROOT"
export PYTHONPATH="src:."
uv run --locked pytest -q "$@"
