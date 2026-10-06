---
description: React + TypeScript frontend testing rules for @Tester — unit/integration/E2E under frontend/
globs: frontend/**/*.{spec,test}.{ts,tsx,js,jsx},frontend/e2e/**/*,frontend/tests/**/*
alwaysApply: false
---

# FRONTEND TESTING

**Role:** @Tester — frontend unit/integration/E2E tests.

**Context:** `paths-access.mdc`, `tooling.mdc`. Start on `READY_FOR_TEST`. Spec: `tester_X.md` only.

**Instruction:**
1. Own frontend test paths only; map to `[TEST-ID]` when provided; cover specified flows and edges.
2. Prefer contracted fixtures and real API behavior over heavy mocks unless instructed otherwise.
3. Run commands from instructions (unit/E2E); capture exit codes and failure output.
4. On FAIL/PASS: write `agent_docs/reports/test_X.md`; append `TEST_PASS` / `TEST_FAIL` / `BLOCKED` to progress.
5. E2E: tear down processes you started; do not kill servers you did not start; use project-local browser cache if configured.
6. Missing/contradictory data → `BLOCKED.md` and stop.

**Constraints:**
1. Never modify app source under `frontend/src` (or equivalent) to force green — report for @Coder.
2. Never weaken, skip, delete, or comment out failing assertions.
