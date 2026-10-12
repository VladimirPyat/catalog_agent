# Test report — S4 capacity tolerance + refine `Current filters` (Tester review)

Date: 2026-10-12. Ticket: `agent_docs/drafts/tickets/s4_tester_review_tolerance_tests.md`.
Under test: tickets `s4_capacity_tb_tolerance`, `s4_agent_refine_current_filters` (Part 1).
Mode: offline. Verdict: **TEST_PASS**. No production code touched (`git diff src/ dev/ config/` empty).

## What changed (tests only)

### `tests/integration/test_taxonomy.py::test_counts_sorting_and_range` [TAX-3]

- Removed the dependency on `catalog.equivalents.equivalent_numbers` (self-consistency check).
- New independent expectation: `$eq` count == facet count for every attribute, except
  `storage.capacity`, where the count of the hand-listed partner (250↔256, 500↔512, 1000↔1024,
  2000↔2048, 4000↔4096 — user decision 2026-10-11, written as literals in the test) is added.

### `tests/integration/test_capacity_tolerance.py` (rewritten, 5 → 18 test cases)

All expectations come from the CSV oracle (`catalog_testlib.oracle` + `db_ids`) and the hand-listed pairs, not from the code under test.

- `test_capacity_eq_matches_both_sizes[pair]`: `$eq` decimal and `$eq` binary both return exactly the CSV rows of {decimal, binary}.
- `test_capacity_pairs_present_in_data_are_really_widened`: checks that 250/256 and 500/512 both exist in the data, so the widening can actually be seen in results.
- `test_capacity_in_widened[...]`: `$in [1024, 2048]`, `[250, 960]` (mixed listed + unlisted), `[512, 500]`, `[240]`.
- `test_capacity_unlisted_values_not_widened`: every storage capacity outside the table (incl. 240, 128, 480, 960, 1920 …) matches only itself.
- `test_ram_capacity_not_widened`: every RAM capacity value matches only itself; `_widen("ram", "capacity", …)` leaves 256 / 512 / 1024 unchanged.
- `test_price_not_widened`: `_widen` leaves price `$eq/$in` and capacity `$gte/$lte` unchanged.
- `test_capacity_applied_kept_as_sent[...]`: `applied` equals the filters as sent (`$eq 1024`, `$eq 256`, `$in [512, 240]`); count equals the CSV oracle.
- `test_validator_accepts_binary_form_only_for_pairs`: storage `$eq 1024` (absent from the data) → `found`; storage 1023, RAM 1024, RAM 256 → `invalid` / `unknown_value`.
- `test_equivalents_table_exact`: `CAPACITY_PAIRS` equals the hand-listed set; `EQUIVALENT_PAIRS` keys are only `("storage", "capacity")`; both directions are checked explicitly.

### `tests/unit/test_agent_refine_filters.py` (6 → 11 tests)

The existing 6 tests were reviewed and kept. Added:
- `test_dual_refine_reset_reclassify_drops_current_filters`: the refine loop ends without `search_with_filters`, so the state is reset and the turn is re-classified. The first search request carries the block; the second search request (a fresh message list) has the raw text and no block.
- `test_dual_refine_without_applied_has_no_block`: `phase=search`, same category, `applied={}`, so the raw text is sent.
- `test_dual_refine_out_of_scope_kept_category_passes_block`: the classifier returns `out_of_scope` and it is normalised to the prior category, so the turn is still a refine and the block is sent.
- `test_single_first_turn_has_no_current_filters`: single mode, fresh session.
- `test_single_refine_reset_reclassify_drops_current_filters`: single mode, reset path. The refine request has the block; the final request has none.
- Helper `_has_block` checks only `role=user` messages, because `search_v1.md` / `single_v1.md` mention `Current filters: {...}` in the system prompt.

## Mutation check (acceptance)

Method: a throwaway pytest plugin outside the test tree (`.cache/tmp/mutation/mutation_plugin.py`, loaded with `-p`) adds the wrong pair `(240, 256)` to `catalog.equivalents` in memory only. `src/` was not edited.

| Variant | Result |
|---|---|
| A: `EQUIVALENT_PAIRS` only | 7 failed / 45 passed |
| B: `EQUIVALENT_PAIRS` + `CAPACITY_PAIRS` (same as a source edit) | 7 failed / 45 passed |

Failing tests (both variants): `test_capacity_eq_matches_both_sizes[250-256]`, `test_capacity_in_widened[sent3]` (`[240]`), `test_capacity_unlisted_values_not_widened`, `test_capacity_applied_kept_as_sent` ×2, `test_equivalents_table_exact`, `test_taxonomy.py::test_counts_sorting_and_range[storage]`.

Control: the previous (HEAD) version of `test_counts_sorting_and_range`, run under the same mutation, gave **5 passed**. This confirms the ticket's concern; the new version fails.

`git diff --stat src/ dev/ config/` after the check: empty.

## Gate

`scripts/dev/check.sh` exited **0**: ruff clean, mypy clean (61 files), bandit with no issues (only the existing `nosec` warnings in `dev/eval/oracle.py`), 567 passed / 24 deselected.

## Findings

No production bugs found. Observations (no action required):
1. 1024 / 2048 / 4096 are absent from the current price list. At the DB level the pairs 1000↔1024, 2000↔2048 and 4000↔4096 only make the validator accept the binary form. Widening that changes results is only visible for 250/256 (3 + 41 rows) and 500/512 (17 + 43 rows).
2. Facet vs search mismatch (accepted by the user): `get_options` lists 250 (3) and 256 (41) separately, while `$eq 256` returns 44.
3. `test_ram_capacity_not_widened` / `test_price_not_widened` import the private `catalog.query._widen`. No RAM capacity value is in the pair table, so a data-level test cannot detect wrongly extending the scope to RAM. Renaming `_widen` will require a test update.

## Next step

Stage sign-off for both tickets (no @Coder action).
