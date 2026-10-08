#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
source "$(dirname "${BASH_SOURCE[0]}")/_targets.sh"
cd "$PROJECT_ROOT"
uv run --locked ruff check "${CODE_TARGETS[@]}" "$@"
