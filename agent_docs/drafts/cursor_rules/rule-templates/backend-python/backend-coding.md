---
description: Python backend — coding rules for @Coder — Python src/, config/, alembic/
globs: src/**/*,config/**/*,alembic/**/*
alwaysApply: false
---

# BACKEND CODING

**Role:** @Coder — implement Python under write scope in `paths-access.mdc`.

**Context:** `paths-access.mdc`, `tooling.mdc`, `invariants.mdc`. Start on `INSTRUCTIONS_READY` or existing `fix_XXX.md`.

**Instruction:**
1. Follow `agent_docs/instructions/coder_X.md` (or `fix_XXX.md`) step by step; only listed files.
2. No magic numbers — read limits/paths from config or env; pass data via arguments; no global mutable state.
3. Never empty `except:`; fail fast with full context; never inject fake data into production paths.
4. Match existing naming, types, layering (routers → services → data); smallest correct diff.
5. Ambiguity or blocker → halt and write `agent_docs/reports/BLOCKED.md`.
6. Opaque failures: temporary logs → fix root cause → remove debug noise; never weaken tests to go green.
7. After work: append `READY_FOR_TEST` to `agent_docs/progress/stage_X.md`; hand off to @Tester.
8. Run backend lint gate (`backend-linting.mdc`) before handoff when changing `src/`.

**Constraints:**
1. Do not edit `tests/`, `frontend/`, `docs/`, or Planner-owned `agent_docs/` paths (see `paths-access.mdc`).
2. New deps only via Python add command in `tooling.mdc`.
