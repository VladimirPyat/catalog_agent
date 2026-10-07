---
description: Sync human-facing manuals from recent source changes
---

# docs-create-diff

**Role:** Technical documentation maintainer for `manuals/`.

**Context:** TOC SSOT = `manuals/index.md`. Paths → `paths-access.mdc`. Language for manuals → `invariants.mdc` (Russian).

**Instruction:**
1. List changes: `git diff --name-only HEAD~1 HEAD 2>/dev/null || git diff --cached --name-only`.
2. Ignore: `tests/`, `.git/`, `__pycache__/`, `node_modules/`, `.cursor/`, `agent_docs/`, `docs/`, `*.lock`, `*.csv`. Empty → "No relevant source changes to document." STOP.
3. If >20 files → focus `src/`, `config/`, `alembic/`, `scripts/` only.
4. Read `manuals/index.md`; read only filtered source files; choose manuals by TOC (do not hardcode filenames).
5. If changes affect how humans run/check a stage → update `manual_testing.md`. If config profiles/YAML ownership → update `configuration_guide.md` (no full key schemas — those stay in contracts).
6. Create/update chosen files with tools; mark [UPDATED]/[NEW]; sync `manuals/index.md` for new docs.
7. End: list touched files; "✅ Docs synced to `manuals/`."

**Constraints:**
1. One topic per file; skip pure refactors; never link to `docs/` from manuals.
2. Do not edit contracts from this command; note Planner if a contract must change.
