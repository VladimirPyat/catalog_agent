# Contract: agent_reply

Status: REFINED in stage S2 (2026-10-10); S3 note 2026-10-11 (options shape + UI mapping); CR-001 fix_005 (2026-10-11). Awaiting broad STABLE after S3 consumes it unchanged.
Changelog:
- Architect v3 draft: results | clarify | compromise | out_of_scope.
- S2 (2026-10-10): frozen dialog — statuses for gates + classifier + search; template messages; no compromise; finish protocol; state in code; error public after retries.
- S2 BUG-001 (2026-10-10): agent-layer search observation flags `too_many` / `within_limit` (code-owned from `max_results`); `get_products_forbidden` guard; re-classify when a refine turn has `applied == {}` or no search. See § Search observation (agent layer).
- S3 Phase A (2026-10-11): document real `options` shape (= `get_options` facets); UI maps facets → plain user text (no agent change); show-as-is still deferred.
- CR-001 / fix_005 (2026-10-11): error paths reset search memory; trace write failure → public `error`; full vs public product ids (results snapshot).
- fix_007 (2026-10-12): Refine rule made explicit — no classifier call on a refine turn; rollback of the classify-first refine from commit `a57baa4` (ticket `s3_agent_category_switch`, «BUG-004» in the commit message). `clarify_used` reset on category switch kept via the zero-filters → `_reset_for_reclassify` path.
- fix_008 (2026-10-13): message templates `clarify/too_many`, `clarify/empty`, `results` name the category by its taxonomy **label** (§ Message templates). Text only — statuses, reasons, decisions and the reply shape unchanged.

- Purpose: the single shape the agent returns to the UI (S3), live tests, and later eval (S4).
- Producer: `src/agent/` orchestrator. Consumers: api/web (S3), `tests/live/`, eval runner (S4).
- Input: user text + session state (see State). Pre-agent gate may short-circuit without LLM.

## Public reply

```json
{
  "status": "<see table>",
  "reason": "<optional machine reason>",
  "message": "<Russian template text>",
  "category": "<slug or null>",
  "applied": {},
  "count": null,
  "options": [],
  "products": [{"id": 0}],
  "state": {},
  "trace_id": "<string>"
}
```

Rules:
- `message` is always a **template** chosen by code from `status` (+ `reason`). The LLM does not author user-facing prose in S2.

### Message templates with category (fix_008)

`render_message(status, *, reason, count, categories, category_label)`; `finish_reply` passes `category_label` = taxonomy `label` of `state.category` at finish time (never the slug). Phrase `в категории «{label}»` is inserted only when the label is non-empty; otherwise the text is the pre-fix_008 wording (never `«—»`).

| status / reason | With label | Without label |
|---|---|---|
| `clarify` / `too_many` | `Найдено 283 позиций в категории «Процессоры» — слишком много для удобного выбора. Уточните фильтры или сузьте запрос.` | `Найдено 283 позиций — слишком много …` (unchanged) |
| `clarify` / `empty` | `По выбранным фильтрам в категории «Процессоры» ничего не найдено. Измените условия поиска (категория и применённые фильтры сохранены в ответе).` | unchanged |
| `results` | `Найдено 12 позиций в категории «Процессоры». Ниже подходящие товары из каталога.` | `Найдено 12 позиций. Ниже …` (unchanged) |

Other templates unchanged. Eval compares statuses, not message text.
- `products` = executor ids only (enriched to cards in S3 via catalog tickets). Never model-invented.
- `applied` / `count` / `category` filled when a search ran (incl. empty/too_many); required in logs/API for empty searches.
- `options` for `clarify` (especially `too_many`) are the **`get_options` facet list** (see below), not flat `{label,value,count}` rows. Else `[]`.
- `compromise` is **not** a public status (nearest-match dropped, D-027).

### `options` shape (actual, from executor)

Same as `get_options` in `tools_api`:

```json
[{"key": "brand", "label": "Производитель", "type": "enum", "unit": null,
  "values": [{"value": "Palit", "count": 12}], "range": null}]
```

S3 UI maps each `values[]` entry to a form submit whose `text` is plain Russian, e.g. `"{label}: {value}"`, then calls `handle_turn` with that string (D-028: no structured choice in the agent).

### Status table

| status | reason (optional) | When |
|---|---|---|
| `bad_input` | — | Pre-gate: empty / no usable text |
| `abuse_suspect` | — | Pre-gate: JSON object or base64-like; **or** classifier: prompt-injection / jailbreak / role hijack |
| `out_of_scope` | — | Classifier: not PC-component selection (normal off-topic, not an attack) |
| `category_unsupported` | — | In-domain but slug not in MVP taxonomy; message lists available categories |
| `multiclass_unsupported` | — | Multi-category / full PC build stub; next turn → phase 1 |
| `clarify` | `too_many` | count > max_results and first clarify |
| `clarify` | `empty` | valid search, count = 0 |
| `clarify` | `rephrase` | step-cap / max_attempts with nothing deliverable (rare) |
| `results` | — | 1…max_results, or forced deliver after one too_many clarify |
| `error` | — | Provider failure or structured-output retries exhausted; user-safe message; details in trace only |

Human-readable scenario copy → `manuals/agent_scenarios.md`.

## Classifier structured output (not the public reply)

```json
{"disposition": "ok | out_of_scope | category_unsupported | multiclass_unsupported | abuse_suspect", "category": "<slug>|null"}
```

- `category` must be a taxonomy/DB **slug** when `disposition=ok`.
- `abuse_suspect` (classifier): injection / role override — distinct from structural pre-gate JSON/base64.
- No user `message` field.

## Search termination (`finish`)

Agent-level structured tool or final parsed object (not a catalog executor tool):

```json
{
  "reason": "goal_reached | max_attempts",
  "outcome": "results | clarify",
  "clarify_reason": "too_many | empty | rephrase | null"
}
```

Code maps finish + session memory → public `status` / `reason` / templates. On invalid JSON: up to `json_retries` then `error`.

## Search observation (agent layer)

The orchestrator post-processes the `search_with_filters` result before the LLM sees it (`src/agent/orchestrator.py` `annotate_search_thresholds`). The catalog executor / `run_tool` output is unchanged (contract `tools_api`); these keys exist only in the agent's tool observation and trace.

| Key | Value |
|---|---|
| `too_many` | `true` when `count > max_results` (`config/agent.yaml`), else `false` |
| `within_limit` | `true` when `0 < count <= max_results`, else `false` |

- Added only for `status` `found` / `empty`; if `count` is not an integer both are `null`; `invalid` results are passed through without them.
- The LLM never compares `count` with the threshold itself; the search prompt tells it to react to the flags (`too_many` → `finish(clarify, too_many)`, `count = 0` → `finish(clarify, empty)`, `within_limit` → `get_products` → `finish(results)`).

`get_products` guard (code): the orchestrator rejects the call, without running the tool, when session memory has `count` null / 0, or `count > max_results` and `clarify_used` is false (first too_many). The model gets `{"status": "invalid", "error": "get_products_forbidden", "detail": …}` as the observation. After one too_many clarify (`clarify_used = true`) `get_products` is allowed even if `count > max_results` (forced deliver, S5).

## State (code-owned, D-009)

Session fields (minimum):

| Field | Meaning |
|---|---|
| `phase` | `classify` \| `search` |
| `category` | slug or null |
| `filters` / last `applied` | from executor |
| `count` | last search count |
| `ids` | ordered product ids for the current search (see § Full vs public ids) |
| `clarify_used` | too_many clarify already done |
| `mode` | `dual` \| `single` from config |
| `history` | compact turn refs (optional for S2) |

Refine: stay in search if the model extracts ≥1 filter for current category; **zero** filters → re-run classifier on the same user text. "Zero filters" is detected by code: the refine turn produced `applied == {}` or did not call `search_with_filters` at all. No separate reset button. New query after delivered results → classify again.

Refine turn = `phase == "search"` with a category (only after a `clarify` reply). On a refine turn there is **no classifier call before the search** (dual: no `classify` request; single: no `finish_classify` step): the text goes to the search model of the prior category with `Current filters: {...}`. Only the zero-filters case resets search memory (`_reset_for_reclassify`: category, applied, count, ids, options, `clarify_used`) and calls the classifier (with the prior-category hint; `out_of_scope` there keeps the prior category for a fresh search). A category switch during refine therefore goes through zero filters → re-classify → fresh `clarify_used`. Known risk: a switch phrase that also carries a filter valid in the prior category stays in the prior category (eval e043 / e044 / e054).

### Full vs public ids (CR-001 / fix_005)

On a **results** deliver path the code owns the product-id fetch (after LLM `get_products` and/or `_ensure_products`):

1. Fetch the **full ordered** id list with `availability_order` from agent config and `limit = min(count, results_snapshot_max_rows)` (`results_snapshot_max_rows` from `config/web.yaml`, threaded into `AgentRuntime` / tool context — not a second soft re-query in the API layer).
2. LLM-visible `get_products` schema stays capped at `max_ids` (`config/agent.yaml`). After a successful LLM `get_products` or ensure, **expand/replace** in-memory `SessionState.ids` with that full ordered list once.
3. Public `AgentReply.products` = first `max_ids` of that list (chat UI may further cap cards to `max_results`).
4. **Compact public `AgentReply.state`:** do **not** dump the full id list into every HTTP JSON `reply.state`. Expose at most the public slice under `ids` (≤ `max_ids`), or omit long id lists. ChatService **persists the in-memory `SessionState`** mutated by `handle_turn` (full `ids`), and must not rebuild session memory solely from a compact `reply.state` that dropped them.
5. HTML results table builds rows from the **stored full ids** (enrich only) — **no** `find_product_ids` re-query and **no** silent truncated fallback. If the full-id fetch fails → public `status=error` for the turn.

## Errors

- Transport retries: `config/llm` / client (`llm_engine`).
- After exhaustion → `status=error`.
- Catalog `invalid` tool results are observations for the model, not public `error`.
- On public `error` paths (`StructuredParseError` exhaustion and unexpected turn failures that still map to `error`): call `_reset_for_reclassify` (clear category / applied / count / ids / options / clarify_used; phase `classify`) **before** `finish_reply("error")`, so `AgentReply.state` does not advertise stale search memory.
- If `write_trace` fails with `OSError`: the turn is a public `status=error` (after memory reset as above). Do **not** return a successful non-error reply that advertises a `trace_id` with no JSONL line on disk.

## Success check

- Product ids ⊂ DB whenever `products` non-empty.
- Every **successful** user turn (any status other than the error-from-trace-write case) has one JSONL trace line for its `trace_id`. Trace write failure → `error`, no successful audit claim.
- Status/reason match `manuals/agent_scenarios.md` for the frozen cases.
- No `compromise`; no LLM-authored `message` in S2.
- Public `error` replies do not carry leftover search fields in `state`.

## Open points

- Exact template strings (Russian) polish in manuals / code map.
- Optional classifier flag for abuse after gate (secondary).
- Show-as-is on `too_many` — deferred (needs agent change → D-028 re-baseline); not S3.
