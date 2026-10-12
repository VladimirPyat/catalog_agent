# Tester instructions — fix_007: no classifier call on refine (revert classify-first)

Status: **READY** (2026-10-12, @Planner). Pair with `agent_docs/instructions/fix_007.md`. Start on `fix_007 READY_FOR_TEST` in `agent_docs/progress/stage_3.md`.
Contract SSOT: `agent_docs/contracts/agent_reply.md` § State «Refine:» (no classifier call on refine; zero filters → reset + re-classify; after `results` → classify).

Run mode: sandbox / offline (FakeLLM + `StubCatalog`, `tests/unit/agent_testlib.py`). No live LLM, no new deps. Live behaviour of switch phrases is covered by the combined S4 eval re-run (e043 / e044 / e054), not here.
Write scope: `tests/unit/test_agent_orchestrator.py`, `tests/unit/test_agent_refine_filters.py`, `tests/web/conftest.py` (docstrings / turn counts only). Never edit `src/` to go green.

## Intended behaviour change (not a weakening)

Tests written for commit `a57baa4` script a classifier turn **before** the refine search (classify-first). The agreed design has no classifier call on refine; a category switch is reached only when the refine search yields zero filters. Rewrite those tests to the agreed flow and keep their intent (switch resets `clarify_used`; same-category refine keeps it). Note each rewrite in the report.

Strong check for «no classifier call»: give the classifier `FakeLLMClient(turns=[])` (any call raises → reply `error`) **and** assert `classify.calls == []`. Single mode: assert the first single-client call offers no `finish_classify` tool (`calls[0]["tools"]` names).

## Existing tests — change list (grepped 2026-10-12)

`tests/unit/test_agent_orchestrator.py`:

| Test | Today | Rewrite to |
|---|---|---|
| `test_refine_without_sf_reclassifies` | classify `gpu` first, then gpu search | restore the pre-a57baa4 script: search turn 1 = `finish` without `search_with_filters` (cpu refine, zero filters) → classifier `ok gpu` → gpu search + results. Assert `len(classify.calls) == 1`, prior-category hint in the classifier user message («Follow-up after searching category `cpu`»), `reply.category == "gpu"`, `count == 7`. |
| `test_category_switch_resets_too_many_budget` | classify `motherboard` first | search turn 1 = `finish` without SF (zero cpu filters) → classifier `ok motherboard` → SF motherboard 47 → `clarify/too_many`. Asserts as today (`status clarify`, `reason too_many`, `category motherboard`, `products == []`, `clarify_used is True`) + `len(classify.calls) == 1` + the second search request has no `Current filters` block and `reply.applied` has no cpu `brand`. |
| `test_same_category_refine_keeps_too_many_budget` | passes, but scripts an unused classifier turn | classifier `FakeLLMClient(turns=[])`; assert `classify.calls == []`; rest unchanged (results, 18). |

`tests/unit/test_agent_refine_filters.py`:

| Test | Rewrite to |
|---|---|
| `test_dual_refine_passes_current_filters`, `test_dual_refine_removal_drops_key` | classifier `turns=[]` + `classify.calls == []` (assertions otherwise unchanged) |
| `test_dual_category_switch_does_not_leak_filters` | search turns: `finish` only (zero cpu filters) → after reclassify `gpu` → gpu SF/results. Assert: first search call **has** the cpu block (refine), the post-reset search call has **no** `Current filters` block, `reply.category == "gpu"`, `reply.applied == gpu_applied`, `len(classify.calls) == 1`. |
| `test_dual_refine_reset_reclassify_drops_current_filters` | one classifier turn (not two); assert `len(classify.calls) == 1` |
| `test_dual_refine_without_applied_has_no_block` | classifier `turns=[]` + `classify.calls == []` (refine with `applied={}` in state still searches first; SF with filters → no reclassify) |
| `test_dual_refine_out_of_scope_kept_category_passes_block` | premise gone (no classifier on refine). Replace with `test_dual_refine_zero_filters_out_of_scope_keeps_prior_category`: refine search = `finish` only → reset → classifier `out_of_scope` → normalised to prior `cpu` → fresh cpu search **without** `Current filters`; `reply.category == "cpu"`; `session.clarify_used` reset (seed `True`, fresh search returns too_many 47 → `clarify/too_many`). |
| `test_single_refine_passes_current_filters` | single turns: `[_search_then_results(...)]` (no `_finish_classify` first). Assert no `finish_classify` among `single.calls[0]["tools"]` names; «Category locked» message carries the block. |
| `test_single_category_switch_does_not_leak_filters` | single turns: `[_finish_only(), _finish_classify("gpu"), _search_then_results("gpu", …)]`. Assert the gpu search call has no block; `reply.category == "gpu"`. |
| `test_single_refine_reset_reclassify_drops_current_filters` | single turns: `[_finish_only(), _finish_classify("cpu"), _search_then_results(...)]`; refine messages = `single.calls[0]`; last call has no block. |
| `test_dual_first_turn_has_no_current_filters`, `test_single_first_turn_has_no_current_filters` | unchanged |

`tests/web/conftest.py`: `script_clarify_then_results` comment «Dual path re-classifies every turn (category-switch reset)» → refine turns are not classified; reduce to one classifier turn. `script_clarify_then_refines`: classifier turns = 1 (first turn only); fix the docstring. `script_search_turns`: docstring OK only if every turn is a `results` turn (new search each time) — reword «re-classified» accordingly. Web assertions themselves unchanged.

## New cases

| ID | Mode | Setup | Expect |
|---|---|---|---|
| `[FIX007-dual-refine-no-classify]` | dual | session `cpu`, `phase=search`, `applied={brand: Intel}`, `clarify_used=True`, `count=47`; classifier `turns=[]`; search SF `{brand, price≤15000}` → 18 → GP → finish results | `status results`, `category cpu`, `classify.calls == []`, trace line `classifier` is null, first search user message starts with `Current filters:` |
| `[FIX007-dual-zero-filters-reset]` | dual | same seed (`clarify_used=True`); search turn = SF with `filters={}` (stub returns `applied={}`) + finish; classifier `ok cpu`; second search SF `{}` → 47 + finish clarify | reset happened: one classifier call (with prior-category hint), reply `clarify/too_many` (fresh budget — would be force-delivered without the reset), `session.clarify_used is True` again, second search request without block |
| `[FIX007-dual-switch-after-too-many]` | dual | seed cpu after too_many (`clarify_used=True`); text «а теперь материнку»; search turn 1 = `finish` only (no SF); classifier `ok motherboard`; SF motherboard 47 + finish clarify | `clarify/too_many`, `category motherboard`, applied has no cpu keys, `len(classify.calls) == 1` |
| `[FIX007-dual-switch-pin]` (design pin, documents the known risk) | dual | seed cpu after too_many; text «тогда материнку AM4 до 13000»; search SF cpu `{socket: AM4, price ≤ 13000}` → 9 → GP → finish results; classifier `turns=[]` | stays `cpu`, `results`, `classify.calls == []` — code does not second-guess a refine that found filters (the live risk is measured by e054; docstring says so) |
| `[FIX007-single-refine-no-classify]` | single | seed as dual-refine-no-classify; single turns `[_search_then_results(cpu, merged)]`; classify client `turns=[]` | results in `cpu`; `single.calls[0]["tools"]` has no `finish_classify`; `classify.calls == []` |
| `[FIX007-single-zero-filters-reset]` | single | seed `clarify_used=True`; single turns `[_finish_only(), _finish_classify("motherboard"), SF motherboard 47 + finish clarify]` | `clarify/too_many`, `category motherboard`, `clarify_used is True` (fresh), post-reset call without block |
| `[FIX007-after-results-classifies]` | dual | turn 1: fresh «процессор Intel» → results (≤10); turn 2 «видеокарта AMD» with classifier `ok gpu` | turn 2 calls the classifier (`len(classify.calls) == 2` over both turns), no `Current filters` block in turn 2 search (contract «New query after delivered results → classify again» unchanged) |

Put the FIX007 cases into `tests/unit/test_agent_orchestrator.py` (or a new `tests/unit/test_agent_refine_no_classify.py` — your choice; `-k agent` must select it).

## Expected red before your rewrite (from `fix_007.md`)

`test_refine_without_sf_reclassifies`, `test_category_switch_resets_too_many_budget`, `test_dual_category_switch_does_not_leak_filters`, `test_single_refine_passes_current_filters`, `test_single_category_switch_does_not_leak_filters`, `test_single_refine_reset_reclassify_drops_current_filters`. If the Coder's handoff lists a different set, record the difference.

## Commands

```bash
source scripts/dev/env.sh
uv run --locked pytest tests/unit/ -q -k "agent"
uv run --locked pytest tests/web/ -q
uv run --locked ruff check tests/unit tests/web
scripts/dev/check.sh
```

## Static checks (report)

- `git diff --stat` for the fix_007 commit: only `src/agent/orchestrator.py`, `manuals/agent_scenarios.md`, `manuals/architecture.md`, progress; no `src/llm/prompts/`, `config/`, `src/agent/models.py`.
- `rg -n "Classify first|Prefer finish_classify" src/agent` → empty.

## Report

Write `agent_docs/reports/test_fix_007.md` (cases, rewrites with reasons, commands, exit codes). Append `TEST_PASS` / `TEST_FAIL` for fix_007 to `agent_docs/progress/stage_3.md`.

## Out of scope

- Live switch behaviour (e043 / e044 / e054) → combined S4 eval re-run (D-028) after fix_007 + fix_005 Pack A/B.
- `tests/live/test_agent_pack.py` — `q09` / `m2_q06a_q06b` already script the agreed flow (first SF returns zero filters); run only with the live gate.
