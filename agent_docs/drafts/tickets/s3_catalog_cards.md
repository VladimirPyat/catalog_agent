# Ticket: catalog product cards (`cards_by_ids` + config)

Status: TEST_PASS (2026-10-11, @Tester) — `cards_by_ids` + `config/cards.yaml` verified; see `agent_docs/reports/test_3_cards.md`. Origin: S3 answers Q4/Q5.
Consumer: S3 web UI / `ChatService` enrichment. Depends on: `products_by_ids` from `s4_product_lookup.md`.
Run mode: sandbox is enough (offline, no network, no new dependencies).

## Why

S3 needs human-readable product rows for cards. Eval (S4) needs the full attribute map via `products_by_ids`. UI should not hard-code which fields to show: a small config keeps the catalog reusable if the price-list shape or domain changes.

Agent, tools, prompts, and `config/agent.yaml` stay untouched → D-028 snapshot rule holds (same as the lookup ticket).

## Scope

File: `src/catalog/cards.py` (new). Config: `config/cards.yaml` (new). Docstrings in Russian, code comments in English.

```python
def cards_by_ids(session: Session, ids: Sequence[int]) -> list[dict[str, Any]]
```

Behaviour:
- Call `products_by_ids(session, ids)` then project each row through `config/cards.yaml`.
- Output order = input order; empty input → `[]`.
- Propagate `LookupError` from lookup (unknown / soft-deleted ids).
- Read-only.

### Default card JSON (MVP)

```json
{
  "id": 412,
  "name": "Видеокарта …",
  "price": "54999.00",
  "availability": "in_stock",
  "model_code": "…",
  "attributes": {}
}
```

- Always include: `id`, `name`, `price`, `availability`, `model_code` (nullable).
- `attributes`: only keys listed in config for that category (or global default). MVP default = **empty object** (full-text `name` is enough for testing); config can add e.g. `brand`, `gpu_model` later without code changes.
- Do not expose `source_id` on the public card unless config opts in (eval uses lookup directly).

### `config/cards.yaml` (proposed)

```yaml
# Global defaults; per-category overrides optional.
defaults:
  fields: [name, price, availability, model_code]
  attribute_keys: []          # empty = no attributes on card
categories:
  gpu:
    attribute_keys: []        # e.g. [brand, gpu_model] later
```

Exact key names locked in the ticket’s coder steps when launched.

## Out of scope

- HTTP routes (S3 `coder_3` wires enrichment).
- Changing `AgentReply.products` (still ids only).
- Playwright, Telegram, deploy.

## Acceptance

- `scripts/dev/check.sh` green.
- Unit/integration tests: projection honouring config; order; empty attributes default; unknown id → `LookupError`.
- No changes under `src/agent/`, `src/llm/`, prompts, `config/agent.yaml`, `config/llm/`, `tool_schemas`, `run_tool`.
- @Coder updates `manuals/architecture.md` (`src/catalog/` list) and `manuals/configuration_guide.md` (cards.yaml).

## Progress

Append to `agent_docs/progress/stage_3.md` (or a short note under stage_4 if run only with S4): `CARDS_READY_FOR_TEST` / `CARDS_TEST_PASS`. Report optional `agent_docs/reports/test_3_cards.md`.
