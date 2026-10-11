#!/usr/bin/env bash
# All offline gates: lint + typecheck + bandit + offline tests.
set -euo pipefail
dir="$(dirname "${BASH_SOURCE[0]}")"
source "$dir/env.sh"
source "$dir/_targets.sh"
cd "$PROJECT_ROOT"

echo "== lint"; "$dir/lint.sh"
echo "== typecheck"; "$dir/typecheck.sh"
echo "== bandit"; uv run --locked bandit -q -r "${PY_TARGETS[@]}" -ll \
  --exclude '*/colab_eval/catalog_agent/*'
echo "== tests"; "$dir/test.sh"
