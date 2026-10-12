# Ticket: UI — current filters on refine stay consistent with the agent

Status: TEST_PASS (fix_006 A1, 2026-10-12), HITL pending — `agent_docs/reports/test_fix_006.md` § Amendment A1: selection block only after `clarify`, hidden after `results`; DEF-006-1 CLOSED (expected behaviour). Was: AMENDMENT PENDING (fix_006 A1, 2026-10-12) — user decision: after `results` the next query is a new search, so status line + chips + «×» render only while the latest reply is `clarify` (`fix_006.md` § Amendment A1, `chat_api.md` § Applied chips); DEF-006-1 closes as expected behaviour once A1 is TEST_PASS. Was: TEST_FAIL (fix_006) — DEF-006-1 open; fix_007 (follow-up after `results` as classify-first new search) REVERTED 2026-10-12 by user: contradicts the agreed refine design; decision pending. Was: TEST_FAIL (fix_006, 2026-10-12) — `agent_docs/reports/test_fix_006.md` DEF-006-1: chip «×» after a `results` turn reaches the agent without `Current filters` (phase resets to classify); chips == applied and removal after clarify pass. Was: INSTRUCTIONS_READY (fix_006) — 2026-10-12; chip cancel text `убери фильтр «{label}: {value}»` (composed into the textarea with JS, user 2026-10-12); removing the last chip → possible reclassify accepted. (Was DRAFT 2026-10-11.) Origin: S4 eval refine findings (`s4_agent_refine_current_filters.md`).
Consumer: `src/web/` (chat page, clarify compose), `tests/web/`.
Run mode: TestClient + HITL (`manuals/manual_testing.md`).

## Why

The chat page already shows current filters («Уже учтено» chips), lets the user add new facet values and cancel old ones. The agent only receives text. Until the agent fix lands, the agent rebuilt filters from the last phrase only, so the chips and the real search could drift apart. After the agent fix the agent will keep current filters by default — so a cancelled chip must reach the agent as an explicit removal in the text.

## Scope

1. Verify: after a refine turn the «Уже учтено» chips equal `reply.applied` (no stale chips, no missing ones).
2. Cancelling an old filter produces explicit text the agent can act on (e.g. «убрать: бренд Gigabyte» / «любой бренд»), not just a silent chip removal on the client.
3. Adding a new facet value keeps the previous filters in the agent's result (check together with the agent fix).
4. One HITL line in `manuals/manual_testing.md`: refine → chips stay; cancel → filter disappears from `applied`.

## Out of scope

- Agent / prompt changes (agent ticket).
- Structured (non-text) filter API from the UI to the agent.

## Acceptance

- TestClient: refine turn renders chips from `applied`; cancel action posts removal text.
- HITL: e040-style flow («процессор Ryzen 5» → «только до 15000») shows both chips and results match.