---
description: React + TypeScript frontend coding rules for @Coder — frontend app
globs: frontend/**/*
alwaysApply: false
---

# FRONTEND CODING

**Role:** @Coder — implement UI under `frontend/` write scope in `paths-access.mdc`.

**Context:** `paths-access.mdc`, `tooling.mdc`, `invariants.mdc`. Start on `INSTRUCTIONS_READY` or `fix_XXX.md`.

**Instruction:**
1. Follow `agent_docs/instructions/coder_X.md` (or `fix_XXX.md`); only listed files under `frontend/`.
2. Match existing React/TS patterns, structure, naming; smallest correct diff.
3. Prefer existing shared components/hooks/utils; keep UI thin — API/state in dedicated modules.
4. Handle loading/error/empty states explicitly; never swallow fetch/UI errors.
5. Ambiguity → `agent_docs/reports/BLOCKED.md` (do not invent API shapes).
6. After work: append `READY_FOR_TEST` to progress; hand off to @Tester.
7. Run frontend lint gate (`frontend-linting.mdc`) before handoff.

**Constraints:**
1. Do not edit backend `src/`, integration `tests/`, `docs/`, or Planner-owned artifacts.
2. No new libraries without explicit user approval (`tooling.mdc`); never weaken frontend tests to go green.
