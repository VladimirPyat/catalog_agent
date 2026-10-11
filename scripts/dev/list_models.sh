#!/usr/bin/env bash
# List models available for configured LLM API keys (openai / nvidia / gemini / qwen).
# Loads known key names from .env via Python helper; never prints key values.
# Usage:
#   scripts/dev/list_models.sh
#   scripts/dev/list_models.sh --providers qwen
#   scripts/dev/list_models.sh --filter flash,turbo,lite
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$PROJECT_ROOT"
uv run --locked python -m dev.eval list-models "$@"
