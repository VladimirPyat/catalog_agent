---
description: React + TypeScript frontend linting gate — before marking frontend coding/fix complete
globs: frontend/**/*.{ts,tsx,js,jsx,css},frontend/package.json
alwaysApply: false
---

# FRONTEND LINTING

**Role:** @Coder / @Tester — lint gate for frontend changes.

**Context:** Commands from `tooling.mdc` (lint → type check → format check).

**Instruction:**
1. Run frontend lint commands before marking coding/fix complete; failures block handoff.
2. Type errors from `type-check` block handoff the same as lint failures.
3. Fix root causes; avoid blanket `eslint-disable` / `@ts-ignore`; record commands and exit codes.
4. Lint-only issues stay here — do not duplicate as @CodeReviewer CRITICAL findings.
5. Missing scripts/tooling → blocker; do not invent an alternate stack.

**Constraints:**
1. Do not disable ESLint/Prettier/TS rules without explicit user approval.
2. Do not change `package.json`/lockfiles to “fix” lint without approval; scope fixes to `frontend/` only.
