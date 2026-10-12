# Ticket: tests — Tester review of capacity-tolerance and refine-filter tests

Status: TEST_PASS (2026-10-12) — see `agent_docs/reports/test_4_tolerance.md`. Drafted 2026-10-11. Origin: tickets `s4_capacity_tb_tolerance` and `s4_agent_refine_current_filters` were implemented by @Coder, who also edited tests owned by @Tester (`paths-access.mdc`).
Consumer: @Tester. Run mode: offline (`scripts/dev/test.sh`).

## Why

1. `tests/integration/test_taxonomy.py::test_counts_sorting_and_range` was modified by @Coder. The expected count for every numeric facet value is now computed with `catalog.equivalents.equivalent_numbers` — the same table the code under test uses. If the table gains a wrong pair (e.g. 240↔256), this test follows it and stays green; it is a self-consistency check, not an independent one.
2. New tests written by @Coder have not had a Tester pass:
   - `tests/integration/test_capacity_tolerance.py` (5 tests);
   - `tests/unit/test_agent_refine_filters.py` (6 tests).

## Scope

1. `test_counts_sorting_and_range`: replace the derived expectation with an independent one — e.g. keep the plain `$eq == facet count` check for attributes without equivalents, and assert the widened storage counts against explicit, hand-listed pairs (or against a direct SQL `IN (...)` on the DB).
2. Review `test_capacity_tolerance.py`: explicit pairs, `$in` widening, non-listed values (240) untouched, scope limited to `storage.capacity` (not RAM, not price), `applied` returned as sent.
3. Review `test_agent_refine_filters.py`: the `Current filters: {...}` block is sent only on same-category refine (dual + single), not on the first turn, not after a category switch / reset.
4. Add missing edge cases if found; no production code changes (report bugs instead).

## Out of scope

- Changing the tolerance rule itself (user decision 2026-10-11: keep 250↔256 / 500↔512 widening; facet count vs search count mismatch accepted).

## Acceptance

- A wrong pair added to `src/catalog/equivalents.py` makes at least one test fail.
- `scripts/dev/check.sh` green; findings recorded in `agent_docs/reports/test_*.md`.
