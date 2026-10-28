# Ticket: ignore invalid filter values, report them, full clarify facets from code

Status: DRAFT (2026-10-13) — agent wrapper + `tools_api` contract change → D-028 (new snapshot + S4 eval re-run). Owner: eval/agent track. Origin: user UI test, query «процессор байкал».

## Observed (trace `data/traces/20261013.jsonl`, «процессор байкал»)

1. Classifier → `ok`, `cpu` (correct).
2. Search model → `search_with_filters {"category":"cpu","filters":{"model":{"$eq":"Байкал"}}}` → `status: invalid`, `errors: [{field: model, reason: unknown_value, allowed: [...]}]`, no query run.
3. Search model → `get_options {"category":"cpu","filters":{},"keys":["model"]}` — model's own choice to narrow facets to `model` (prompt does not regulate `keys`; tool schema allows it).
4. `finish {outcome: clarify, clarify_reason: rephrase}`.
5. Code (`policy.decide_from_memory`): `count=62 > max_results` → `clarify too_many`; `options_for_reply` returns `state.options` as is → UI shows only «Модель». `_ensure_options` fills the full set only when `state.options` is empty.

With «процессор интел» the filter is valid, `get_options` is called without `keys` → full facet set.

Note: allowed values are already in the tool JSON schema (`enum` per attribute, `src/catalog/tools.py::_value_schema`), but providers do not enforce `enum` in non-strict mode, so the model can still send a value outside the list.

## Live check (2026-10-13, qwen dual, 2 reps per query; `data/tmp/invalid_values.log`)

| Query | qwen-flash | qwen-plus |
|---|---|---|
| процессор байкал | 2/2 sends `model=Байкал` (invalid) → `get_options keys=[model]` → facets «Модель» only | 2/2 searches `{}` directly → full facet set |
| процессор эльбрус | 2/2 sends `brand=Elbrus` (invalid); rep1 ends `clarify/rephrase` with **no count and no facets**; rep2 facets narrowed to 3 keys | 2/2 `{}` → full facet set |
| процессор intel байкал | 2/2 Intel applied, Байкал silently dropped; facets narrowed to 3 keys | 2/2 Intel applied, Байкал silently dropped; full facets |
| видеокарта matrox | 1/2 sends `brand=Matrox` (invalid), facets «Производитель» only | 2/2 sends `brand=Matrox` first, then recovers with `{}`; rep2 facets narrowed to 3 keys |
| видеокарта ati | 2/2 `gpu_vendor=AMD`, 7 results (correct: ATI = legacy AMD) | same |

Conclusions: flash sends values outside the enum in ~60% of these queries, plus less often but not never (Matrox). Narrowed facets come from the model's `keys` choice in both models. Nobody tells the user that a value was dropped. Parts 1–3 below are needed regardless of the model.

Eval cases added (draft dataset, gold = desired behaviour after this ticket): e059 «процессор эльбрус до 10000» (only price applies, results), e060 «видеокарта ati» (gpu_vendor=AMD, results), e061 «видеокарта matrox до 7000» (only price, too_many), e062 «процессор intel байкал до 20000» (mixed valid/invalid, too_many), e063 «процессор байкал до 8000» (only price, results; price added because bare «процессор байкал» = 62 rows, outside the dataset too_many band 11..25). The ignored-value note and the full facet set are not scored by `dev/eval` yet — check by hand or extend the scorer with this ticket.

## Desired behaviour (user, 2026-10-13)

Handle in code, not in the prompt:

1. **Ignore invalid values, keep valid ones.** `search_with_filters` (and `get_options` / `get_products` with the same filters) with some invalid filter entries (`unknown_value`, possibly `unknown_key` / `bad_op` / `bad_type`) runs the query with the valid subset and returns a normal `found | empty` result plus the error list (e.g. `errors` / `ignored: [{field, reason, value, suggest}]`). `applied` contains only what was actually applied. All entries invalid → query over the category with no filters (same as `{}`), errors listed. Decide in the contract whether this is a new status or `found|empty` + non-empty `errors`; update `agent_docs/contracts/tools_api.md` (§ Invalid result shape, statuses) and tool descriptions.
2. **Clarify facets from code.** For `clarify too_many` the buttons are built by code from the category's full facet set over the actually applied filters (`get_options` without `keys`), not from the model's narrowed `get_options` call. (Either always recompute in `_deliver`/`_ensure_options`, or ignore model `keys` for the reply facets.)
3. **Tell the user.** Reply text mentions ignored values, e.g. «Значение «Байкал» (Модель) не найдено в каталоге и не учтено.» (template-owned text, `agent_reply` contract; the model does not write user text).
4. Expected result for «процессор байкал»: category «Процессоры», no filters applied, `clarify too_many` with the full facet set for processors + the ignored-value note.

## Scope / constraints

- Files (expected): `src/catalog/executor.py` / validator path, `src/catalog/tools.py`, `src/agent/orchestrator.py` (`_deliver` / `_ensure_options` / `_update_memory`), `src/agent/policy.py`, `src/agent/templates.py`, contracts `tools_api.md`, `agent_reply.md`; prompt `search_v1.md` only if the observation shape changes.
- Do not change refine / re-classify rules from `efa325e`.
- Tests: unit (validator partial apply, tool result shape), agent offline (facets full set after invalid value, ignored-value note), eval case «процессор байкал» (+ one with mixed valid/invalid filters, e.g. «процессор intel байкал»).
- D-028: new snapshot + S4 eval re-run after the change.
