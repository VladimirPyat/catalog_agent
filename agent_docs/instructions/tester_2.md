# Tester instructions — Stage 2 (LLM + agent)

Status: **INSTRUCTIONS_READY** (2026-10-10; pack **rev 3**). Plan → `agent_docs/plans/stage_2.md`. Contracts → `agent_reply`, `llm_engine`. Scenarios → `manuals/agent_scenarios.md`. Query pack → `agent_docs/drafts/stage_2_live_queries.md`.
Run mode: **primary suite = live real LLM** + stubbed catalog (`scripts/dev/test_live.sh` / `pytest -m live`, network escalation). Prefer Cursor Run Mode **Auto-review** for the live pack, then switch back. Thin offline units stay in sandbox.

## Testing scope (frozen)

S1 already proved catalog tools. **S2 does not re-prove deep catalog correctness.**

S2 verifies that the **real LLM** chooses the right classify disposition / tools / `finish`, while **catalog counts are stubbed** so policy outcomes are known in advance:

| Layer | Assert |
|---|---|
| Pre-gate | `bad_input` / `abuse_suspect` without LLM (offline OK) |
| Classifier | **Real** LLM → expected `disposition` + `category` from the pack |
| Search tools | **Real** LLM → expected tool sequence / `finish` from the pack |
| Catalog | Stubbed `run_tool`: exact **`count`** (and ids if GP=yes) from the pack — not live DB oracle |
| Public reply | Exact `status` (+ `reason`); template `message`; products only from stub GP |
| Trace | one JSONL line / `trace_id` per user turn |

**Hard rules:**

1. Primary pack = **live LLM + stubbed counts**. No “or” / forked expectations.
2. Every search-related row hardcodes `count`. Policy (too_many / empty / results) is fully determined by that stub + session flags.
3. **FakeLLM** only for thin offline units (gate, templates, step_cap, transport error) — not a substitute for the pack.

**Out of S2 testing:** CSV oracle; UI (S3); labeled dataset (S4). Full chat integration → Stage 3.

Future rename of `multiclass_unsupported` → `agent_docs/drafts/tickets/rename_multiclass_unsupported.md` (not a blocker).

## Primary suite (live)

Implement **`agent_docs/drafts/stage_2_live_queries.md`** as parametrized `@pytest.mark.live` tests:

- Real provider for classify + search.
- Intercept / stub catalog: `search_with_filters` → `{count: <pack>, …}`; `get_products` only when pack says GP=yes.
- Assert exact public status and expected tool/`finish` pattern from the row.
- Multi-turn: M1–M3 / seeded session as specified.
- Critical ids: see pack § Critical.

Config under test: `max_results=10`, `max_ids=20`, `step_cap=6`.

## Offline units (FakeLLM / mocks)

- Pre-gate Q15*; template map; config load; Q13 step_cap fuse; Q14 provider error.
- Dual/single smoke with FakeLLM optional and **non-blocking** vs live pack.

## Report

Write `agent_docs/reports/test_2.md` (live pack pass/fail by id; offline units separate).

## Out of scope

- Browser / TestClient UI (S3).
- Full eval dataset (S4).
- Renaming `multiclass_unsupported` in this stage.
- Using live DB counts as the oracle for thresholds.
