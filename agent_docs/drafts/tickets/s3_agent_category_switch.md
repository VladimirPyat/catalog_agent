# Ticket: reset search budget on category switch

Status: **fix_007 TEST_PASS** (2026-10-12, `agent_docs/reports/test_fix_007.md`; offline: switch via zero filters resets `clarify_used`, no filter leak; known risk pinned by `[FIX007-dual-switch-pin]`; HITL + e043/e044/e054 live re-run pending). Was: **REWORK via fix_007** (2026-10-12) — the classify-first refine from commit `a57baa4` contradicts the agreed refine design (no classifier on refine) and is removed by `agent_docs/instructions/fix_007.md`. Kept: `clarify_used` reset on a category switch, now only via zero filters → `_reset_for_reclassify` + re-classify. `e054` gold unchanged; risk: a switch phrase with a filter valid in the old category stays there (e043/e044/e054 in the combined S4 re-run). Was: **DONE** (2026-10-11) — fixed as BUG-004 (`agent_docs/reports/bug_004.md`). Backend/agent; **not** S3 web fixer BUG-003. Origin: HITL S3 (item 4).
Consumer: agent search loop / session policy. **D-028:** edits under `src/agent/` → new agent snapshot + re-baseline S4 eval.

### Eval impact (checked 2026-10-11)

Current S4 draft has **category switch** cases `e043` / `e044` (group `switch`) after **`clarify/empty`**. Refine cases `e040`–`e042` stay in the **same** category after too_many. The HITL bug was too_many→switch→force-deliver; empty→switch *should* also clear `clarify_used` (same reset on category change) — verify both in unit tests.

**TODO before freeze / after agent fix — add eval case:**
1. **Switch after too_many:** e.g. cpu → `clarify/too_many` → user asks for motherboard (broad) → expect **fresh** `clarify/too_many` (not `results` with max_ids dump). Gold must assume reset of `clarify_used` on category change.

Keep `e043`/`e044` as empty→switch coverage; confirm they still pass after the fix (counter reset on reclassify).

Run mode: sandbox offline unit tests + optional live smoke; no new deps.

## Why

User flow: start in category A (e.g. CPU) → hit `too_many` → `clarify_used=True` → then ask for a **different** category (e.g. motherboard). Observed: delivery skips a fresh clarify and dumps up to `max_ids` as if the previous too_many budget still applied.

Root cause (likely): refining search path keeps non-empty `applied` / does not reclassify, so `_reset_for_reclassify` / category-entry reset of `clarify_used` never runs while `clarify_used` stays `True` → `decide_from_memory` force-delivers.

## Scope

1. When the effective category slug **changes** (reclassify to another catalog category, or explicit empty-filter reclassify protocol), reset at least: `clarify_used`, `applied`, `ids`, `count`, `options` (same spirit as `_reset_for_reclassify` + successful classify entry).
2. Harden detection of “user switched product type” so the search loop cannot deliver under the old category’s clarify budget.
3. Unit tests: session with `clarify_used=True`, category `cpu`, user text that classifies to `motherboard` (FakeLLM) → next too_many path can clarify again; no silent force-delivery of old filters.
4. Update `manuals/agent_scenarios.md` only if user-visible behaviour text changes.

## Out of scope

- Web UI / ChatService (BUG-003).
- Adding printer/monitor categories to the catalog.
- Changing `max_results` / `max_ids` defaults unless required for the fix.

## Acceptance

- Offline test proves category switch clears `clarify_used`.
- `scripts/dev/check.sh` green.
- Progress note under `stage_2` or `stage_3` + short report; S4 baseline re-run called out in handoff (D-028).
### Done (dataset gold)
- Eval case `e054`: cpu too_many → motherboard AM4 DDR4 ≤13000 → expect fresh clarify/too_many. FAILs until agent fix lands.
