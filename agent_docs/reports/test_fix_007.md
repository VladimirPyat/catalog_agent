# Test report — fix_007: no classifier call on refine (revert a57baa4 classify-first)

Date: 2026-10-12 · Role: @Tester · Spec: `agent_docs/instructions/tester_fix_007.md` · Impl: `agent_docs/instructions/fix_007.md` · Contract: `agent_docs/contracts/agent_reply.md` § State «Refine:».
Run mode: sandbox, offline (FakeLLM + `StubCatalog`, `tests/unit/agent_testlib.py`). No live LLM, no new deps.

## Verdict: **TEST_PASS**

Refine with ≥1 filter stays in the prior category with no classifier call (dual: classify client untouched; single: no `finish_classify` step). Zero filters (`applied == {}` or no `search_with_filters`) → `_reset_for_reclassify` (incl. `clarify_used=False`) → one classifier call with the prior-category hint → fresh search without `Current filters`. After `results` the next query is classified again. No defects found.

## Expected red before rewrite

Baseline `pytest tests/unit/ -q -k agent` on the Coder's code: **6 failed / 49 passed** (EXIT 1). Failing set = exactly the list in `tester_fix_007.md` § Expected red and the Coder handoff (no difference):
`test_agent_orchestrator.py::test_refine_without_sf_reclassifies`, `::test_category_switch_resets_too_many_budget`; `test_agent_refine_filters.py::test_dual_category_switch_does_not_leak_filters`, `::test_single_refine_passes_current_filters`, `::test_single_category_switch_does_not_leak_filters`, `::test_single_refine_reset_reclassify_drops_current_filters`.

## Files changed (tests only)

| File | Change |
|---|---|
| `tests/unit/test_agent_orchestrator.py` | 3 tests rewritten to the agreed flow (below) |
| `tests/unit/test_agent_refine_filters.py` | 8 tests rewritten / 1 replaced; helpers `_has_block`, `_finish_only` moved up, + `_tool_names` |
| `tests/unit/test_agent_refine_no_classify.py` | **New** — 7 `[FIX007-*]` cases |

`tests/web/conftest.py` **not** edited (parent constraint: tests/web only if broken by fix_007; all 63 web tests are green). Stale comments remain: l. 248 «Dual path re-classifies every turn (category-switch reset)» and the `script_clarify_then_refines` classifier count (l. 366, `1 + len(refine_applied)` turns, only 1 is consumed now). Cosmetic, harmless (scripts over-provision classifier turns); follow-up for a later web-test touch.

## Rewrites (intended behaviour change, not a weakening)

All tests below scripted a classifier turn **before** the refine search (classify-first, commit `a57baa4`). Protective intent kept: a category switch still resets `clarify_used` and never leaks old filters; same-category refine keeps the budget. Every rewrite *adds* a call-count assertion.

| Test | Rewrite |
|---|---|
| `test_refine_without_sf_reclassifies` | search turn 1 = `finish` only (zero cpu filters) → classifier `ok gpu` → gpu SF/GP/results. + `len(classify.calls) == 1`, hint «Follow-up after searching category \`cpu\`» in classifier user message, first search carries `Current filters:`; `category gpu`, `count 7` kept |
| `test_category_switch_resets_too_many_budget` | search turn 1 = `finish` only → classifier `ok motherboard` → SF 47 → `clarify/too_many`. Asserts kept (`clarify`, `too_many`, `motherboard`, `products == []`, `clarify_used is True`) + `len(classify.calls) == 1`, second search request has no `Current filters`, `reply.applied` has no cpu `brand` |
| `test_same_category_refine_keeps_too_many_budget` | classifier `turns=[]` + `classify.calls == []`; results / 18 kept |
| `test_dual_refine_passes_current_filters`, `test_dual_refine_removal_drops_key` | classifier `turns=[]` + `classify.calls == []` |
| `test_dual_category_switch_does_not_leak_filters` | search turns `finish` only → reclassify `gpu` → gpu SF/results. First search call **has** the cpu block, post-reset call has none; `category gpu`, `applied == gpu_applied`, `len(classify.calls) == 1` |
| `test_dual_refine_reset_reclassify_drops_current_filters` | one classifier turn (was two) + `len(classify.calls) == 1` |
| `test_dual_refine_without_applied_has_no_block` | classifier `turns=[]` + `classify.calls == []` + results in `cpu` |
| `test_dual_refine_out_of_scope_kept_category_passes_block` | premise gone → replaced by `test_dual_refine_zero_filters_out_of_scope_keeps_prior_category`: `finish` only → reset → classifier `out_of_scope` → normalised to `cpu` → fresh cpu search without block; seed `clarify_used=True`, fresh SF 47 → `clarify/too_many` (budget reset proven) |
| `test_single_refine_passes_current_filters` | single turns `[_search_then_results]`; + no `finish_classify` in `single.calls[0]` tools; «Category locked» message carries the block |
| `test_single_category_switch_does_not_leak_filters` | single turns `[_finish_only, _finish_classify("gpu"), _search_then_results("gpu")]`; first call has block, last none; `category gpu`, `applied == gpu_applied` |
| `test_single_refine_reset_reclassify_drops_current_filters` | single turns `[_finish_only, _finish_classify("cpu"), _search_then_results]`; refine messages = `single.calls[0]`; + `len(single.calls) == 3` |

## New cases (`tests/unit/test_agent_refine_no_classify.py`)

| ID | Test | Result |
|---|---|---|
| `[FIX007-dual-refine-no-classify]` | `test_fix007_dual_refine_no_classify` | PASS — results/cpu/18; `classify.calls == []` with `turns=[]`; trace `classifier` is null; first search message starts with `Current filters:`; `clarify_used` kept |
| `[FIX007-dual-zero-filters-reset]` | `test_fix007_dual_zero_filters_reset` | PASS — SF `{}` → reset → 1 classifier call with hint → fresh SF 47 → `clarify/too_many` (would be force-delivered without reset); post-reset search without block |
| `[FIX007-dual-switch-after-too-many]` | `test_fix007_dual_switch_after_too_many` | PASS — «а теперь материнку»: `finish` only → `ok motherboard` → `clarify/too_many`, applied without cpu keys, 1 classifier call |
| `[FIX007-dual-switch-pin]` **KNOWN RISK** | `test_fix007_dual_switch_pin_known_risk` | PASS (asserts current design behaviour, documented in docstring) — «тогда материнку AM4 до 13000» with cpu SF `{socket: AM4, price ≤ 13000}` → stays `cpu`, `results`, no classifier call. Live risk measured by e043/e044/e054 (combined S4 re-run) |
| `[FIX007-single-refine-no-classify]` | `test_fix007_single_refine_no_classify` | PASS — first single call offers `search_with_filters`, no `finish_classify`; 1 single call; classify client untouched |
| `[FIX007-single-zero-filters-reset]` | `test_fix007_single_zero_filters_reset` | PASS — `finish` only → `finish_classify` (tools == `[finish_classify]`) → motherboard 47 → `clarify/too_many`, `clarify_used` fresh, post-reset call without block |
| `[FIX007-after-results-classifies]` | `test_fix007_after_results_classifies` | PASS — 2 turns, `len(classify.calls) == 2`, turn 2 classifier message has no follow-up hint, turn 2 search without block, `category gpu` |

## Commands and exit codes

| Command | Result |
|---|---|
| `uv run --locked pytest tests/unit/ -q -k "agent"` (baseline, before rewrite) | EXIT 1 — 49 passed / 6 failed (expected list) |
| `uv run --locked pytest tests/unit/ -q -k "agent"` | EXIT 0 — 62 passed, 102 deselected |
| `uv run --locked pytest tests/web/ -q` | EXIT 0 — 63 passed |
| `uv run --locked ruff check tests/unit tests/web` | EXIT 0 |
| `scripts/dev/check.sh` | EXIT 0 — ruff / mypy (61 files) / bandit clean; 597 passed, 24 deselected |

Mutation check (new tests vs the HEAD classify-first orchestrator in a `.cache/` copy) was **not completed**: first attempt failed on config path resolution (copied tree lacked `config/`), the follow-up command was denied by the workspace-boundary hook; not retried. Red-before-green evidence = the 6 baseline failures above; the strong «no classifier» checks (`turns=[]` → any call would yield `status error`, plus `calls == []`) cannot pass under classify-first.

## Static checks

- `rg -n "Classify first|Prefer finish_classify" src/agent` → empty (EXIT 1).
- `git diff --stat` in `src/agent/`: only `orchestrator.py` (−66 lines, two refine blocks removed). `src/agent/models.py`, `policy.py`, `src/llm/prompts/` untouched. fix_007 is not committed yet; the working tree also holds uncommitted fix_006+A1 changes (`src/api/`, `src/web/`, `config/web.yaml`, manuals) — attributed to fix_006, not fix_007. `manuals/agent_scenarios.md` S9/S10 + paragraph changed as instructed.
- Reviewed `_run_dual` / `_run_single`: no `_classify(` / `_await_finish_classify(` before `_run_search_loop` in a refine branch; single mode passes the original `[system, user]` list to `_await_finish_classify` after reset (`_run_search_loop` copies `prior_messages`).

## Defects

None.

## Known risk (not a defect, by design)

Switch phrase with a filter valid in the prior category stays there and, with `clarify_used=True`, force-delivers the old category — pinned by `[FIX007-dual-switch-pin]`; live coverage e043 / e044 / e054.

## Next step

User HITL (fix_006 + A1 + fix_007, real model) → commits (fix_006+A1, then fix_007) → fix_005 Pack A/B → combined S4 eval re-run (D-028).
