---
description: Turn the approved masterplan into project rules — folders, tooling, domain rules, prune list, docs bootstrap (manual, step by step)
---

# arch-bootstrap

**Role:** @Architect right after the masterplan is approved, or the agent in the current chat when the user invokes `/arch-bootstrap` (optionally with a step name: `folders`, `tooling`, `rules`, `prune`, `docs`) to repeat steps.

**Context:** Input → `agent_docs/plans/masterplan.md` (`masterplan.mdc`). Examples → `.cursor/rule-templates/`: discover by listing `**/*.md` there and reading each file's front matter `description` (or first heading); the `README.md` catalog is only a hint and may lag behind. Policy → `invariants.mdc`, `paths-access.mdc`, `documentation.mdc`. Output → drafts under `agent_docs/drafts/cursor_rules/` (mirror `.cursor/` paths); the human copies them into `.cursor/`.

**Instruction:**
0. Check `MASTERPLAN_APPROVED` in `agent_docs/progress/masterplan.md`; missing → stop and ask the user to finish @Architect first. With a step argument run only that step; otherwise run steps 1–5 in order. After each step: Russian summary of what was drafted and why, then **STOP** and ask **"Жду ✅ для следующего шага или правок."**
1. **folders** — fill `Project folders` in `agent_docs/drafts/cursor_rules/rules/paths-access.mdc` from masterplan section 6 (folders) and module owners in `agent_docs/plans/system_design.md`: the full working-folder map — one row per module code folder (`src/<pkg>/<module>/`), its tests folder, data subfolders (raw / processed / generated), config files, optional-catalog folders (`alembic/`, `models/`, …), and generated/runtime folders (path, purpose, writer, tracked/ignored). Mandatory folders are not repeated. Every folder a later rule or instruction names must appear here.
2. **tooling** — draft `rules/tooling.mdc` for the masterplan libraries (section 5): pick the closest `tooling-*` template, keep only sections for stacks that exist, list `scripts/dev/*` wrappers (env, test, lint, typecheck, check, …) as the preferred commands. Wrappers themselves are code → name them as a task for the first @Planner stage; do not write them here.
3. **rules** — for each module in masterplan section 6 (rule packs): pick the matching template(s), adapt paths, stack, contract names, and globs to this project; write `rules/<name>.mdc`. Each rule names its folders explicitly — where the role writes code, tests, data, config — using only paths from the `Project folders` map, and its `globs` match exactly those folders. No template → do not invent one silently: list it under **«Нет шаблона»** in the step summary (component, stack, why it needs rules) with options: (a) draft it now on `_skeleton.md`, (b) the user adds a template and reruns `/arch-bootstrap rules`, (c) skip — rules for it come later from @Planner stages. Draft only after the user picks (a). Never copy project-specific facts from a template (old paths, product names, file names).
4. **prune** — follow `/prune-domain-rules`: list active `.cursor/rules/*.mdc` and `.cursor/agents/*.md` that this project does not need (e.g. UI rules when `docs/` states there is no frontend), with a reason each; give the user the exact `mv … .trash/` commands. Do not move anything yourself.
5. **docs** — bootstrap `README.md`, `manuals/` stubs + `index.md`, baseline `.gitignore` per `documentation.mdc` (skip files that already exist; for `.gitignore` only add missing lines).
6. Final summary: list of drafts, one copy command (`cp -r agent_docs/drafts/cursor_rules/{rules,agents,commands} .cursor/` adjusted to what exists), prune commands, and the first stage for @Planner. Append `BOOTSTRAP_DRAFTED` to `agent_docs/progress/masterplan.md`.

**Constraints:**
1. Write only `agent_docs/drafts/cursor_rules/**`, `agent_docs/progress/masterplan.md` (append), and in step 5 `README.md`, `manuals/`, `.gitignore`.
2. Never write under `.cursor/`, never edit the masterplan (gaps → ask the user, note for @Architect).
3. Do not install packages or create code folders — that happens in planned stages.
