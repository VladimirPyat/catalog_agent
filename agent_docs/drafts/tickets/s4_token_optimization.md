# Ticket: cut input tokens per turn (search loop payload)

Status: DRAFT (2026-10-17) — agent + tools contract + prompt change → D-028 (new snapshot + S4 eval re-run, all providers). Owner: agent track. Origin: S4 model comparison (`agent_docs/reports/eval_s4_models_colab.md`): 17–25k input tokens per user turn, output only 100–200; input dominates cost for every provider.

## Measurements (2026-10-17, offline, real DB/taxonomy; `data/tmp/measure_prompt.py`)

Sizes in characters (Russian + JSON ≈ 3 chars/token).

| Part (sent on **every** search-loop LLM call) | cpu | gpu / mb / ram / storage |
|---|---|---|
| system prompt `search_v1.md` text | 3.1k | 3.1k |
| `{{filter_schemas}}` in system (indent=2, `values_sample`) | 2.5k (1.4k compact) | 1.5–1.8k |
| tool schemas, total | **18.0k** | **9.1–10.1k** |
| — `search_with_filters` | 5.9k | 2.9–3.3k |
| — `get_options` | 6.1k | 3.1–3.5k |
| — `get_products` | 6.0k | 3.0–3.4k |

Tool results appended to history: `search_with_filters` ≈ 80, `get_products` ≈ 200, **`get_options` 2.1–3.7k**.

Real usage, qwen-flash run3 (input tokens per turn, median): classifier-only turns 1.4k; 2 tool events 12.1k; **3 tool events (typical: search → get_options|get_products → finish) 18.4k**; 4–7 events 35–57k.

### Where the tokens go

1. **The filter schema (all keys + `enum` of all values) is repeated 4×** per call: in each of the three tool schemas (`search_with_filters`, `get_options`, `get_products` all take `filters`) and once more as `values_sample` in the system prompt.
2. **The whole payload is resent on every step** of the tool loop (system + tools + growing history): a 3-step turn pays it 3×.
3. **`get_options` result (2–4k chars) goes into history**, although clarify buttons are (or will be, ticket `s4_ignore_invalid_filter_values` part 2) built by code from the full facet set.
4. Cross-turn history is already minimal (category + `Current filters`, tens of tokens) — **not** a cost driver.

## Proposal (incremental; eval after each step)

Keep the dual pipeline: classifier picks one category, the search model sees **only that category's filters** — no "all categories in one prompt" (tried earlier, lower accuracy).

1. **One copy of the filter schema.** Only `search_with_filters` carries `filters` with `enum`. `get_options` / `get_products` operate on the last applied filters from session memory (`state.applied`) — no `filters` argument (or optional, without enum). Drop `values_sample` from the system prompt (or keep it compact without enum in tools — one copy either way). Compact JSON (`separators=(",", ":")`). Expected: cpu tools 18k → ~6k chars, others 9–10k → ~3.3k.
2. **Model does not call `get_options` / `get_products`.** After `search_with_filters` the code already knows `too_many` / `within_limit` / empty and decides the status (`policy.decide_from_memory`); code fetches facets (`_ensure_options`) and ids (`_ensure_products`) itself. The model's job per turn: one `search_with_filters` (+ retry on `invalid`), then `finish` — or no `finish` at all if the runtime stops after the first valid search. Removes the 2–4k `get_options` result and 1–2 LLM steps per turn; also removes eval failure classes seen across models: self-narrowing after `get_options` (gpt-4.1 e057/e061, qwen-plus e035, gemini-pro e063), forbidden `get_products`, repeated `finish`.
3. **Trim `search_v1.md`.** Policy hints about `too_many` / `get_products` / `get_options` become obsolete; keep filter mapping rules, numeric rules, refine / re-classify rules.
4. **Stable prefix for provider caching.** System + tools first, identical across turns of a category; user message last (OpenAI caches ≥1024-token prefixes automatically, cached input ×0.25 price).

Expected effect: typical turn = classifier (~1.4k tokens) + one search call (~2–3k tokens) instead of ~18k → roughly **4–6× fewer input tokens**, fewer steps → lower latency.

## Open questions

- Does removing the model's `get_options` hurt mapping of slang / unknown values? (Today some models call it to look up values; with step 1 the `enum` is still in the `search_with_filters` schema.)
- Refine / re-classify rule (`efa325e`) relies on "search with `{}` then finish" — keep as is.
- Single mode (shelved) — out of scope.
- Classifier — out of scope (user, 2026-10-17): one JSON call without tools, ~4.8k chars (rules + few-shot 3.7k, category list 1.1k), ~1.4k tokens, <10% of a typical turn; not called on same-category refine.

## Acceptance

- Measured: median input tokens per turn on the S4 dataset (qwen-flash and gpt-4.1) reported before/after; target ≥ 3× reduction.
- S4 eval case pass not lower than baseline for qwen-flash and gpt-4.1 (manual accepts as in `eval_s4_models_colab.md`).
- Contracts `tools_api.md` (tool args), `llm_engine.md` (loop), prompt version bump (D-028).
