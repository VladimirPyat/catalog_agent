# Tester instructions — fix_008 (chip toggles, category label, console logging)

Status: **READY** (2026-10-13, @Planner; all product decisions approved by the user 2026-10-13). Pair with `agent_docs/instructions/fix_008.md`. Start on `fix_008 READY_FOR_TEST` in `agent_docs/progress/stage_3.md`.
Contract SSOT: `agent_docs/contracts/chat_api.md` (§ ChatService `remove_filters`, § Applied chips → removal toggles, `messages[].category_label`, § Console logging, HTTP table) and `agent_docs/contracts/agent_reply.md` (§ Message templates with category).

Run mode: sandbox / offline (FakeLLM TestClient, stdlib `html.parser` / regex, `caplog` / `capsys`). No Playwright, no live LLM, no new deps. HITL with the real LLM → `manuals/manual_testing.md` (the user runs it; otherwise mark skipped in the report).

Write scope: `tests/web/`, `tests/unit/` (+ `tests/web/conftest.py` scripts/fixtures). Never edit `src/`, `config/`, prompts to go green. Do not touch `agent_docs/plans/stage_3_1.md`, `agent_docs/progress/stage_3_1.md`, `agent_docs/drafts/tickets/s3_1_*.md`, fix_005 files.

Report: `agent_docs/reports/test_fix_008.md` (cases with PASS/FAIL, rewritten tests list with reason, commands + exit codes, defects). Append `fix_008 TEST_PASS` / `TEST_FAIL` to `agent_docs/progress/stage_3.md`.

## Intended behaviour changes (rewrites, not weakening)

fix_006 chip-removal semantics are replaced by user decision 2026-10-13. Rewrite (do not delete coverage) every assertion in `tests/web/test_web_fix006.py` that expects `remove_text`, `убери фильтр «…»`, `data-remove-phrase`, `data-filters-compose`, a separate chips `<form>` or a chip submit button — known spots: `_Page` chip collection (~l.97), `test_web_006_js_compose` (~l.231), `test_web_006_chip_remove_markup` (~l.301–348), `_assert_selection_hidden` / `_assert_selection_shown` (~l.349–372), `test_web_006_chip_remove_post` / `_clarify` + `_assert_chip_removal_reaches_agent` (~l.398–550), `test_web_006_view_phase_gate` (`remove_text` key, ~l.515), `test_web_006_escape` (~l.688). New markers: chips are `input[type=checkbox][name=remove_filter]` inside `form.chat-form`; the hidden/shown helpers should key on `applied-filters` + `name="remove_filter"`. Keep the A1 visibility assertions (block only while `phase == "search"`) and the facet (`data-append`) assertions unchanged. List each rewritten test in the report.

`tests/unit/test_agent_templates.py` needles (`Найдено`, `слишком много`, `ничего не найдено`) should stay green; extend it per B below.

## A — chip toggles + `remove_filter(s)`

Setup hint: a clarify page with ≥2 applied keys (e.g. `brand` + `price`) — reuse/extend `script_clarify_then_refines` / `script_search_turns` in `tests/web/conftest.py`. Seam check: wrap `api.chat_service.handle_turn` via `monkeypatch` with a recorder that copies `session.applied` / `session.phase` on entry, then delegates to the real function; additionally inspect search `FakeLLMClient.calls[-1]` user content (`Current filters: {…}`).

| ID | Setup | Expect |
|---|---|---|
| `[FIX008-A-markup]` | clarify page with applied `{brand, price}`, `GET /` | Exactly one `<form class="chat-form" method="post">`; it contains `#chat-text` textarea, the submit «Отправить», a `fieldset.applied-filters`, and per chip an `<input type="checkbox" name="remove_filter" value="{key}">` **without** `checked`, with an `aria-label` starting «Убрать фильтр»; a `<label for=…>` «×» per checkbox (ids unique). Page contains none of: `remove_text`, `убери фильтр`, `data-remove-phrase`, `data-filters-compose`. Clarify facet buttons still `name="text"` + `data-append` (unchanged). |
| `[FIX008-A-empty-state]` | clarify with `applied == {}` | «фильтры пока не заданы» shown; no `name="remove_filter"` anywhere |
| `[FIX008-A-js]` | `GET /static/js/clarify_compose.js` | 200; still has `preventDefault`, `data-append`, `data-clarify-compose`, `chat-text`; **no** `data-remove-phrase`, `data-filters-compose` |
| `[FIX008-A-css]` | `GET /static/css/chat.css` | contains `applied-filters__toggle` and a `:checked` rule (visual toggle without JS) |
| `[FIX008-A-post-one]` | clarify `{brand, price}`; `POST /` form `text="дешевле"`, `remove_filter="brand"` | 303; recorder: `applied` keys at `handle_turn` entry == `{price}`, user text == `"дешевле"` (no removal phrase); search LLM last user content has `Current filters:` with `price` and without `brand` |
| `[FIX008-A-post-all]` | same, `remove_filter=["brand","price"]` (repeated field) | recorder: `applied == {}` at entry; search LLM user content has **no** `Current filters:` prefix (agent behaviour unchanged; possible re-classify is accepted) |
| `[FIX008-A-unknown]` | `remove_filter=["nope","brand"]` + `caplog.set_level(INFO, "api.chat_service")` | 303 (no 4xx/5xx); recorder: `brand` gone, `price` kept; one INFO record from `api.chat_service` naming `brand` as removed and `nope` as ignored; record text has no filter **values** (e.g. not `Intel`, not `15000`) and not the full conversation id |
| `[FIX008-A-value-not-key]` | `remove_filter="Бренд: Intel"` | ignored (applied unchanged at entry) |
| `[FIX008-A-phase]` | (1) results turn (phase `classify`) with stored applied, then `POST /` `text="ещё"`, `remove_filter="brand"`; (2) fresh session | recorder: applied at entry equals the stored applied (nothing removed); INFO log says ignored by phase; 303 |
| `[FIX008-A-empty-text]` | clarify `{brand, price}`; `POST /` `text=""`, `remove_filter="brand"` | 400 banner page; `handle_turn` not called; next `GET /` still shows both chips |
| `[FIX008-A-json]` | clarify via JSON; `POST /v1/chat` `{"text":"дешевле","remove_filters":["brand"]}` | 200; recorder as in post-one |
| `[FIX008-A-json-shape]` | `{"text":"x","remove_filters":"brand"}`; `{"text":"x","remove_filter":["brand"]}`; `{"text":"x"}` | 422; 422 (`extra="forbid"`); 200 (default `[]`, behaviour as before) |
| `[FIX008-A-json-empty]` | `{"text":"","remove_filters":["brand"]}` after clarify | 400; stored applied unchanged |
| `[FIX008-A-service]` | `ChatService.handle(WEB_CHANNEL, cid, "дешевле", remove_filters=["brand"])` directly | same as post-one; `count` / `options` of the stored state not touched by the service before the turn (agent re-searches) |
| `[FIX008-A-escape]` | chip key / value containing `<script>` (stub applied) | escaped in `value=`, `aria-label=` and text; no raw `<script>` |

## B — category label in message text

| ID | Setup | Expect |
|---|---|---|
| `[FIX008-B-tpl]` (unit, `tests/unit/test_agent_templates.py`) | `render_message("clarify", reason="too_many", count=283, category_label="Процессоры")`; `("results", count=12, category_label="Процессоры")`; `("clarify", reason="empty", category_label="Процессоры")` | exact strings from `agent_reply.md` § Message templates (too_many, results); empty contains `в категории «Процессоры»` and `ничего не найдено` |
| `[FIX008-B-fallback]` (unit) | same calls with `category_label=None` and `""` | exactly the pre-fix_008 texts (`Найдено 283 позиций — слишком много …`, `Найдено 12 позиций. Ниже …`); never `в категории`, never `«—»` |
| `[FIX008-B-other]` (unit) | `category_unsupported`, `out_of_scope` with a `category_label` | text unchanged (label ignored) |
| `[FIX008-B-web]` | `script_clarify_too_many` and `script_results` via JSON | `reply.message` contains `в категории «{taxonomy label}»` (label from the stub taxonomy, **not** the slug); `messages[-1].category_label == label`; user messages `category_label is None`; `reply.category` still the slug; status/reason unchanged |
| `[FIX008-B-none]` | `script_out_of_scope` via JSON | `messages[-1].category_label is None`; message unchanged |
| `[FIX008-B-html]` | clarify too_many, `GET /` | assistant message text with `в категории «…»` rendered (escaped) |

## C — console logging

Use a fixture that snapshots and restores `logging.getLogger()` handlers + level (and env `LOG_LEVEL` via `monkeypatch`) so no handler leaks into other tests.

| ID | Setup | Expect |
|---|---|---|
| `[FIX008-C-once]` | call `core.log_setup.configure_logging()` twice | root has exactly one handler with the module's handler name; root level `INFO` |
| `[FIX008-C-level]` | `LOG_LEVEL=DEBUG` → DEBUG; `LOG_LEVEL=nonsense` → INFO + a WARNING record | as stated |
| `[FIX008-C-uvicorn]` | record `handlers` / `propagate` / `level` of `uvicorn`, `uvicorn.error`, `uvicorn.access` before and after `configure_logging()` | unchanged |
| `[FIX008-C-app]` | `with TestClient(create_app(runtime=…)) as client:` (lifespan runs), clarify then `POST /` with `remove_filter`; `capsys`/`capfd` | our root handler present; captured stderr contains a line with ` INFO api.` (e.g. the `chat app ready` or removal line) in the configured format |
| `[FIX008-C-format]` | emit `logging.getLogger("api.x").info("hello")` after configure | stderr line matches `^\S+ \S+ INFO api\.x: hello$` (asctime, level, name, message) |

## Regression

```bash
source scripts/dev/env.sh
uv run --locked pytest tests/web -q
uv run --locked pytest tests/unit/test_agent_templates.py tests/unit/test_agent_orchestrator.py tests/unit/test_agent_refine_filters.py tests/unit/test_agent_refine_no_classify.py -q
uv run --locked ruff check tests/
scripts/dev/check.sh
```

All must exit 0. Unexpected red outside the rewrite list above → defect in the report (do not adapt the test). HITL rows to verify in `manual_testing.md`: toggle «×» without JS, toggle back, Submit with text → chip gone and `Current filters` in the trace; message «… в категории «…»»; INFO lines in the uvicorn console.
