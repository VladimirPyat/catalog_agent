---
description: Python backend — linting gate — before marking Python coding/fix complete
globs: src/**/*,tests/**/*.py,alembic/**/*,pyproject.toml
alwaysApply: false
---

# BACKEND LINTING

**Role:** @Coder / @Tester — lint gate for Python changes.

**Context:** Commands from `tooling.mdc` (lint → type check → security). Paths → `paths-access.mdc`.

**Instruction:**
1. Run backend lint commands before marking coding/fix complete; failures block handoff.
2. Security findings (bandit) are CRITICAL — fix immediately.
3. Include `tests/test_linting.py` in the normal pytest run when present.
4. Fix root causes; avoid blanket `# noqa`; record commands and exit codes in progress/report.
5. Lint-only issues stay here — do not duplicate as @CodeReviewer CRITICAL findings.
6. If tooling/config is missing → blocker; do not invent an alternate stack.

**Constraints:**
1. Do not disable lint rules without explicit user approval.
2. Scope fixes to backend paths only (`src/`, related configs).
