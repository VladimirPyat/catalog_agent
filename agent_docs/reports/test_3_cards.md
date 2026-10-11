# Test report: S3 catalog cards (`cards_by_ids`)

**Verdict:** PASS  
**Date:** 2026-10-11  
**Ticket:** `agent_docs/drafts/tickets/s3_catalog_cards.md`  
**Progress tag:** `CARDS_TEST_PASS`

## Scope under test

- `src/catalog/cards.py` — `cards_by_ids(session, ids)`
- `config/cards.yaml` — default projection (empty `attribute_keys`)
- Depends on `products_by_ids` (`src/catalog/lookup.py`, already TEST_PASS)

## Tests added

File: `tests/integration/test_catalog_cards.py` (patterns/fixtures aligned with `tests/integration/test_catalog_lookup.py`)

| ID | Case | Result |
|---|---|---|
| CARDS-1 | Default projection: MVP fields, empty `attributes`, no `source_id`/`category`; values match CSV | PASS |
| CARDS-2 | Input order + duplicates preserved; empty input → `[]` | PASS |
| CARDS-3a | Unknown id → `LookupError` | PASS |
| CARDS-3b | Soft-deleted id → `LookupError` | PASS |
| CARDS-4 | Temp config: per-category `attribute_keys` projected; other categories stay empty | PASS |
| CARDS-5 | `source_id` absent by default; present only when listed in `fields` | PASS |

## Commands

```text
uv run --locked pytest tests/integration/test_catalog_cards.py -q --tb=short
# 6 passed

scripts/dev/check.sh
# lint: All checks passed
# typecheck: Success (40 source files)
# bandit: ok
# tests: 468 passed, 24 deselected
# EXIT: 0
```

## D-028 / acceptance scope check

No changes under `src/agent/`, `src/llm/`, prompts, `config/agent.yaml`, `config/llm/`, `tool_schemas`, or `run_tool` for this ticket. `cards.py` is non-tool (docstring only mentions `tool_schemas`).

## Findings

None. Implementation matches ticket acceptance.

## Next step

Stage / parent may proceed with S3 consumers that call `cards_by_ids` (e.g. ChatService enrichment in `coder_3`). No @Coder action required for this ticket.
