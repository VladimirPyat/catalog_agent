# Ticket: cap on consecutive user turns without results (category-switch loop guard)

Status: PLANNED in `agent_docs/plans/stage_3_1.md` § 2.3–2.4 (2026-10-13; quota unit = user request, not LLM call). Was: DRAFT (2026-10-13) — stage 3.1, together with the per-IP call quota. Origin: user UI test after `efa325e` (loop hypothesis confirmed).

## Problem

Within a category the agent may clarify only once (`clarify_used`), then results are forced. A category switch resets `clarify_used`, so a user can get `clarify` indefinitely by switching categories on every refine. Each such turn costs LLM calls (up to ~15 in dual mode).

## Decisions (user, 2026-10-13)

- Counter = user turns in a row whose reply is `clarify` (any reason: `too_many`, `empty`, `rephrase`). `empty` (found 0) counts as clarify.
- Any `results` **or** refusal (`out_of_scope`, `category_unsupported`, `multiclass_unsupported`, `abuse_suspect`, `bad_input`) resets the counter: a refusal ends the search and the next query starts a new one. Refusals are still counted by the per-IP call quota.
- Limit: **4** — on the 4th clarify turn in a row (i.e. after 3 category switches) output what is there (best effort): products for the current category + applied filters (first `max_results` in chat + results-table link as for normal results); if count is 0 or no category → message "start a new query" and reset the dialog state.
- Value configurable (YAML), default 4.
- Placement: around the agent (chat service / middleware layer), not inside `handle_turn` — no agent business-logic change, eval (`handle_turn` direct) unaffected. Forced output marked in the message/trace (`reason=forced`) and logged.
- Reset by «Очистить диалог».
- Stage 3.1 planning deviation (2026-10-13, @Planner): `bad_input` (whitespace-only) does **not** reset the counter — otherwise whitespace messages would bypass the cap inside a free open quota request; `error` does not change it either. Exact rules → `contracts/chat_api.md` § No-results loop cap.

## Dependency

Stage 3.1 quota counter (`agent_docs/plans/stage_3_1.md`, quota unit question) — design both together.
