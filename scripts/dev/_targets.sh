# shellcheck shell=bash
# Code roots that exist right now (src/ appears in a later stage); sourced by lint/typecheck/check.
CODE_TARGETS=()
for _d in src dev tests; do
  [ -d "$PROJECT_ROOT/$_d" ] && CODE_TARGETS+=("$_d")
done
PY_TARGETS=()
for _d in src dev; do
  [ -d "$PROJECT_ROOT/$_d" ] && PY_TARGETS+=("$_d")
done
unset _d
