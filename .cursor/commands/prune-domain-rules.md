---
description: Prune unused domain rule packs during project planning (Architect)
---

# prune-domain-rules

**Role:** Agent in the current chat, when the user runs `/prune-domain-rules` or `/arch-bootstrap prune` (bootstrap / project shape change).

**Context:** Scan `.cursor/rules/` and `.cursor/agents/` on disk; project shape from `agent_docs/plans/masterplan.md` (rule packs section) and `Project folders` in `paths-access.mdc` (or its draft). Agents cannot move files inside `.cursor/` — the human applies the result. Do **not** maintain a separate always-on pack list.

**Instruction:**
1. Detect present trees and stack: mandatory folders + `Project folders`, manifests (`pyproject.toml`, …), and the masterplan rule-packs section.
2. List `.cursor/rules/*.mdc`. Always keep: `invariants.mdc`, `paths-access.mdc`, `tooling.mdc`, `agent-delegation.mdc`. Treat the rest as candidates.
3. Propose keep / disable (reason per file), e.g. no UI component → disable `frontend-*`; no presentation track → disable `pptx-presentation.mdc`. Optionally same for unused `agents/`.
4. **Warn** the user which files will leave active context; **STOP** for ✅ (or edited list).
5. After ✅: give the user the exact commands to run (`mkdir -p .trash && mv .cursor/rules/<file>.mdc .trash/`, same for agents). Restore later from `.trash/` if needed.
6. Ensure the `paths-access.mdc` / `tooling.mdc` drafts still match the remaining stack (no paths or commands for removed parts).
7. Russian summary: kept, to-trash list, draft edits.

**Constraints:**
1. Never `rm`; never disable `invariants.mdc`, `paths-access.mdc`, `tooling.mdc`, or `agent-delegation.mdc`.
2. Do not invent packs; only files present on disk.
