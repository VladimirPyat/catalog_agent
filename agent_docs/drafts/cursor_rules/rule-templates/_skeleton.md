---
description: <one line — who uses this rule and for what; this text drives agent-requested loading>
globs: <comma-separated paths this rule attaches to, e.g. src/<component>/**/*>
alwaysApply: false
---

# <COMPONENT> <CODING | LINTING | TESTING | DESIGN>

**Role:** <@Coder | @Tester | @Planner> — <what they do under this rule>.

**Context:** `paths-access.mdc`, `tooling.mdc`, `invariants.mdc`<, contracts: `agent_docs/contracts/<name>.md`>. Start on <progress status>.

**Instruction:**
1. Follow the current instruction file step by step; only listed files.
2. <component-specific architecture rule: layering, allowed imports, data flow>
3. <component-specific correctness / security rule>
4. <verification: which command from `tooling.mdc` (prefer `scripts/dev/*`) must pass before handoff>
5. Ambiguity or blocker → `agent_docs/reports/BLOCKED.md` and stop.
6. After work: append the progress status; hand off to the next role.

**Constraints:**
1. <write scope limits beyond `paths-access.mdc`>
2. No new dependencies outside `tooling.mdc`; never weaken tests to go green.

<!-- Keep it under ~40 lines. Do not restate invariants / paths-access / tooling — reference them. -->
