# Ticket: rename status `multiclass_unsupported`

Status: OPEN — not an S2 blocker. Do at code review or when multiclass lands (S5+).  
Created: 2026-10-10 (user feedback after S2 coder ship).

## Problem

Public / classifier disposition name `multiclass_unsupported` is awkward: multiclass selection will exist someday, so “unsupported” sounds permanent/wrong.

## Proposal (pick one at fix time)

| Candidate | Notes |
|---|---|
| `multiclass_deferred` | Clear “not in this version” |
| `build_unsupported` | Emphasizes full-PC / multi-part builds |

Also rename matching templates, manuals (`agent_scenarios.md`), contracts (`agent_reply`), prompts, and tests in one change.

## Out of scope now

Do **not** change S2 production enums mid-flight; document only until the rename PR.
