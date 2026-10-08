# shellcheck shell=bash
# Code roots that exist right now; sourced by lint/typecheck/check.
# CODE_TARGETS = ruff; PY_TARGETS = mypy + bandit.
CODE_TARGETS=()
for _d in src dev tests alembic; do
  [ -d "$PROJECT_ROOT/$_d" ] && CODE_TARGETS+=("$_d")
done
PY_TARGETS=()
for _d in src dev; do
  [ -d "$PROJECT_ROOT/$_d" ] && PY_TARGETS+=("$_d")
done
unset _d
