# shellcheck shell=bash
# Project-local temp and cache dirs, so nothing needs write access outside the workspace.
# Sourced by every scripts/dev/* wrapper; agents may also run it once per shell session:
#   source scripts/dev/env.sh

_project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

export PROJECT_ROOT="$_project_root"
export TMPDIR="$_project_root/.cache/tmp"
export UV_CACHE_DIR="$_project_root/.cache/uv"
export RUFF_CACHE_DIR="$_project_root/.cache/ruff"
export MYPY_CACHE_DIR="$_project_root/.cache/mypy"
# Runtime modules (core, db, catalog, ...) live directly in src/; dev/ is imported from the root.
export PYTHONPATH="$_project_root/src:$_project_root${PYTHONPATH:+:$PYTHONPATH}"

mkdir -p "$TMPDIR" "$UV_CACHE_DIR" "$RUFF_CACHE_DIR" "$MYPY_CACHE_DIR"

unset _project_root
