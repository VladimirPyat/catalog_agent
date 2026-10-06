---
description: Python backend — testing rules for @Tester — pytest under tests/
globs: tests/**/*,**/test_*.py
alwaysApply: false
---

# BACKEND TESTING

**Role:** @Tester — write/run backend tests.

**Context:** `paths-access.mdc`, `tooling.mdc`. Start when progress status is `READY_FOR_TEST`. Spec: `agent_docs/instructions/tester_X.md` only.

**Instruction:**
1. Own `tests/` write scope only; map cases to `[TEST-ID]` when provided; cover happy path and specified edges.
2. Prefer contracted/real fixtures over synthetic mocks unless instructions say otherwise.
3. Run test command from `tooling.mdc` unless instructions override; capture exit codes and assertion diffs.
4. On FAIL/PASS: write `agent_docs/reports/test_X.md` (expected vs actual, required @Coder action).
5. Append `TEST_PASS` / `TEST_FAIL` / `BLOCKED` to `agent_docs/progress/stage_X.md` (append-only).
6. Contradictory requirements or missing data → `agent_docs/reports/BLOCKED.md` and stop.

**Constraints:**
1. Never modify `src/` or app config to make tests pass — report for @Coder.
2. Never weaken, skip, delete, or comment out failing assertions to get green.
