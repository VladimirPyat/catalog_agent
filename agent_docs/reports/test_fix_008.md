# Test report — fix_008 (chip toggles, category label, console logging)

Date: 2026-10-13. Role: @Tester. Spec: `agent_docs/instructions/tester_fix_008.md`. Contracts: `chat_api.md` (§ ChatService `remove_filters`, § Applied chips → removal toggles, `messages[].category_label`, § Console logging, HTTP table), `agent_reply.md` (§ Message templates with category).
Run mode: sandbox, offline (FakeLLM TestClient, stdlib `html.parser`, `caplog` / `capsys`). No live LLM, no new deps, no `src/` edits.

**Verdict: TEST_PASS**

## Commands and exit codes

| Command | Exit | Result |
|---|---|---|
| `uv run --locked pytest tests/web -q` | 0 | 89 passed (63 before + 26 new) |
| `uv run --locked pytest tests/unit/test_agent_templates.py tests/unit/test_agent_orchestrator.py tests/unit/test_agent_refine_filters.py tests/unit/test_agent_refine_no_classify.py tests/unit/test_log_setup.py -q` | 0 | 55 passed |
| `uv run --locked ruff check tests/` | 0 | clean |
| `scripts/dev/check.sh` | 0 | ruff / mypy / bandit clean; 671 passed, 24 deselected (632 at READY_FOR_TEST + 39 new) |
| `rg -n "remove_text\|data-remove-phrase\|data-filters-compose\|filter_remove_text\|убери фильтр" src/` | 1 | no matches |
| `git diff --stat src/agent/` | 0 | only `templates.py` and `orchestrator.py` (the `finish_reply` hunk) |

## Review of the coder's rewrites in `tests/web/test_web_fix006.py`

All 8 rewrites follow the new contract. None is weakened: removal-phrase assertions became checks on toggle markup and the reduced `applied`. The A1 visibility assertions and the facet (`data-append`) assertions are unchanged.

| Test | Rewrite | Assessment |
|---|---|---|
| `test_web_006_js_compose` | needles `data-filters-compose` / `data-remove-phrase` moved to "must be absent"; `data-append` added | OK |
| `test_web_006_chips_eq_applied_and_markup` | `_chip_labels` reads `aria-label` from `remove_filter` checkboxes (label part before `": "`) | OK — chips == `reply.applied`; the A1 hidden check after results is kept |
| `test_web_006_chip_remove_markup` | checkbox `name=remove_filter`, values `{brand, price}`, inside `form.chat-form` (POST /), unchecked, unique ids with `<label for>`, `aria-label` prefix, no old markers | OK — stricter than before |
| `test_web_006_chip_remove_post` / `_clarify` (helper `_assert_chip_removal_reaches_agent`) | POST `text="покажи варианты"` + `remove_filter=price`; the search LLM gets `Current filters` = `{brand}` only plus the user text; no `убери фильтр` | OK — now checks the reduced `applied` (stronger than the old "phrase reached the LLM") |
| `test_web_006_clarify_then_results_selection` (via `_assert_selection_shown` / `_hidden`) | markers switched to `chip_toggles()` + `name="remove_filter"` | OK |
| `test_web_006_view_phase_gate[search-1-True]` | exact dict `{key, label, value}` (no `remove_text`) | OK — exact equality |
| `test_web_006_escape` | chip `value == "brand"`, `aria-label` ends with the (unescaped) EVIL value | OK; the raw-`<script>` / `&lt;script&gt;` page checks are kept |

`test_web_006_chips_empty_state` also had its markers updated (`name="remove_filter"` absent); this is equivalent.

## New / changed test files

- `tests/web/test_web_fix008.py` (NEW, 26 tests): parts A and B, plus `[FIX008-C-app]`.
- `tests/unit/test_log_setup.py` (NEW, 6 tests): `[FIX008-C-once|level|uvicorn|format]`; a fixture snapshots and restores the root level and the named handler and clears `LOG_LEVEL`.
- `tests/unit/test_agent_templates.py` (extended, +7 tests): `[FIX008-B-tpl|fallback|other]`. The existing `Найдено` / `слишком много` / `ничего не найдено` needles are still green.

Seam: a recorder wraps `api.chat_service.handle_turn` and deep-copies `SessionState` on entry before delegating to the real function. The tests also check the search `FakeLLMClient.calls[-1]` user content (`Current filters: {…}`).

## Cases

| ID | Test(s) | Result |
|---|---|---|
| `[FIX008-A-markup]` | `test_fix008_a_markup` | PASS — one `form.chat-form` (POST) holding `#chat-text`, «Отправить», one `fieldset.applied-filters`; 2 unchecked checkboxes `remove_filter={brand,price}`, `aria-label` «Убрать фильтр…», `<label for>` «×», unique ids; no old markers; facets are still `name=text` submit + `data-append` in a separate form |
| `[FIX008-A-empty-state]` | `test_fix008_a_empty_state` | PASS |
| `[FIX008-A-js]` | `test_fix008_a_js` | PASS |
| `[FIX008-A-css]` | `test_fix008_a_css` | PASS — `.applied-filters__toggle:checked ~` rule present; the toggle is not `display:none` |
| `[FIX008-A-post-one]` | `test_fix008_a_post_one` | PASS — 303; `applied` at entry `{price}`; text `"дешевле"`; LLM gets `Current filters: {"price": …}` and no `brand` |
| `[FIX008-A-post-all]` | `test_fix008_a_post_all` | PASS — `applied == {}`; no `Current filters:` prefix |
| `[FIX008-A-unknown]` | `test_fix008_a_unknown`, `test_fix008_a_blank_and_duplicate_keys` | PASS — exactly 1 INFO record `removed=['brand'] ignored=['nope'] phase=search`; `conv` = first 8 chars only; no values (`Intel`, `15000`, `$eq`, `$lte`); blanks dropped, ` brand ` stripped, duplicates logged once |
| `[FIX008-A-value-not-key]` | `test_fix008_a_value_not_key` | PASS |
| `[FIX008-A-phase]` | `test_fix008_a_phase_after_results`, `test_fix008_a_phase_fresh_session` | PASS — `applied` at entry == stored `applied`; log `phase=classify removed=[] ignored=['brand']`; 303 |
| `[FIX008-A-empty-text]` | `test_fix008_a_empty_text` (`""` and `"   "`) | PASS — 400 banner; `handle_turn` not called; both chips still shown |
| `[FIX008-A-json]` | `test_fix008_a_json` | PASS |
| `[FIX008-A-json-shape]` | `test_fix008_a_json_shape[str, singular-name, non-str-items, absent, empty-list]` | PASS — 422 / 422 / 422 / 200 / 200; no removal log when the list is absent or empty |
| `[FIX008-A-json-empty]` | `test_fix008_a_json_empty` | PASS — 400; stored `applied` unchanged |
| `[FIX008-A-service]` | `test_fix008_a_service` | PASS — `applied` `{price}` at entry; `count` / `options` / `ids` / `category` untouched |
| `[FIX008-A-escape]` | `test_fix008_a_escape` (+ `test_web_006_escape`) | PASS — key and value with `<script>` escaped in `value=`, `aria-label=` and text |
| `[FIX008-B-tpl]` | `test_fix008_templates_with_label` | PASS — exact strings from `agent_reply.md` |
| `[FIX008-B-fallback]` | `test_fix008_templates_fallback[None, "", "   "]`, `test_fix008_templates_default_arg_is_fallback` | PASS — pre-fix_008 texts exactly; no `в категории`, no `«—»` |
| `[FIX008-B-other]` | `test_fix008_templates_other_statuses_ignore_label[category_unsupported, out_of_scope]` | PASS |
| `[FIX008-B-web]` | `test_fix008_b_web[too_many-cpu, results-gpu]` | PASS — `в категории «Процессоры»` / `«Видеокарты»` (label, not slug); `messages[-1].category_label` == label; user messages `None`; `reply.category` is still the slug |
| `[FIX008-B-none]` | `test_fix008_b_none` | PASS |
| `[FIX008-B-html]` | `test_fix008_b_html` | PASS |
| `[FIX008-C-once]` | `test_fix008_c_once` | PASS — one named handler; root INFO; other root handlers untouched |
| `[FIX008-C-level]` | `test_fix008_c_level_debug`, `_invalid`, `_arg_wins` | PASS — DEBUG; `nonsense` → INFO + 1 WARNING; a re-call re-levels the same handler; an explicit argument overrides env |
| `[FIX008-C-uvicorn]` | `test_fix008_c_uvicorn` | PASS — handlers / propagate / level unchanged |
| `[FIX008-C-app]` | `test_fix008_c_app` | PASS — lifespan installs the handler; stderr has `… INFO api.main: chat app ready` and `… INFO api.chat_service: remove_filters … removed=['brand']` |
| `[FIX008-C-format]` | `test_fix008_c_format` | PASS — `^\S+ \S+ INFO api\.x: hello$`; DEBUG suppressed at INFO |

## Defects

None.

## Observations (no action required)

- **OBS-008-1 (low, contract-consistent):** `POST /v1/chat {"text": "   ", "remove_filters": ["brand"]}` after a clarify turn returns 200 `bad_input`. The removal **is** applied before `handle_turn` (stored `applied` = `{price}`), and the gate then sets `phase = classify`, so the chips disappear anyway. The contract rejects only `""` (whitespace is a turn), and the HTML route strips the text first (400, no removal), so the UI is not affected. Probed ad hoc; no test pins this behaviour. If "no removal on a whitespace turn" is wanted for JSON clients, that is a @Planner decision.
- `configure_logging()` runs in every TestClient lifespan, so the root handler (level INFO) stays installed for the rest of the pytest session. This is harmless: it writes to the current `sys.stderr`, which pytest captures. The new C tests snapshot and restore it.

## HITL (`manuals/manual_testing.md`)

Skipped: offline gate, the user runs it. Rows to check: toggle «×» without JS and toggle it back (nothing sent, textarea untouched); Submit with text → chip gone and `state_before.applied` without the key in the trace; message «… в категории «…»»; INFO lines in the uvicorn console (`chat app ready`, `remove_filters …`).

## Next step

fix_008 offline gate is green → user HITL → commits A/B/C (+ tests) when the user asks.
