# Tester instructions — S3 UI pack (fix_006)

Status: **READY** (2026-10-12, @Planner; user answers Q1–Q4 applied — Google Sheets link only, no price-file route). Pair with `agent_docs/instructions/fix_006.md`. Start on `fix_006 READY_FOR_TEST` in `agent_docs/progress/stage_3.md`.
Contract SSOT: `agent_docs/contracts/chat_api.md` (§ Clarify button → text, § Applied chips → removal text, § Price list link, HTTP/Config tables).

Run mode: sandbox / offline (FakeLLM TestClient, stdlib `html.parser` / regex). No Playwright, no live LLM, no new deps. HITL with the real LLM is in `manuals/manual_testing.md` (fill if the user runs it; otherwise mark skipped).

Write scope: `tests/web/` (+ `tests/web/conftest.py` fixtures/scripts as needed). Never edit `src/`, `src/web/`, `config/` to go green.

## Intended behaviour change (not a weakening)

`[WEB-clarify-button]` currently asserts the BUG-004 state: facet buttons are `type="button"` and `value="Бренд: Intel"` never appears in HTML. CR-001 IMP-8 reverses exactly this (facets are now submit buttons with `name="text" value="Бренд: Intel"`; JS intercepts). Rewrite that test to the new contract (case U1 + U2) and note the change in the report. All other existing assertions stay.

`[WEB-004-facets-hide]` must keep passing unchanged (chips use `data-filters-compose` / `data-remove-phrase`, not the clarify markers).

## TestClient cases

| ID | Setup | Expect |
|---|---|---|
| `[WEB-006-noscript-form]` (U1) | clarify too_many (`script_clarify_too_many`), `GET /` | Facets are inside a `<form … method="post" action="/" … data-clarify-compose>`; for «Бренд: Intel» there is a `<button type="submit" name="text" value="Бренд: Intel" data-append="Бренд: Intel">`; `<details>`/`<summary>` kept; `<noscript>` text says click sends a message (no «неактивны» wording) |
| `[WEB-006-noscript-post]` (U2) | clarify then results script (`script_clarify_then_results` or equivalent); HTML `POST /` form `text="Бренд: Intel"` (what the facet button submits) | 303 → `GET /` shows the user message «Бренд: Intel» and the next assistant reply; search FakeLLM received the text (same `handle_turn` path as typing) |
| `[WEB-006-js-compose]` (U3) | `GET /static/js/clarify_compose.js` | 200; contains `preventDefault`, `data-clarify-compose`, `data-filters-compose`, `data-remove-phrase`, `chat-text`; `<script type="module" src=…clarify_compose.js>` still on the page |
| `[WEB-006-chips-eq-applied]` (U4) | two turns: search with applied `{brand}` → refine adds price (FakeLLM scripted so the second `search_with_filters` returns applied `{brand, price}`); after each turn compare `GET /` chips to JSON `reply.applied` | Chip set (labels/keys) == keys of `reply.applied` after turn 1 and after turn 2 (no stale, no missing); values formatted (`до 15 000` etc.) |
| `[WEB-006-chip-remove-markup]` (U5) | after U4 turn 2 | Chips wrapped in `<form … method="post" action="/" … data-filters-compose>`; each chip has `<button type="submit" name="text" value="убери фильтр «{label}: {value}»" data-remove-phrase="…">` with an `aria-label` starting «Убрать фильтр»; empty applied → «фильтры пока не заданы» and no chip form |
| `[WEB-006-chip-remove-post]` (U6) | POST `/` with `text` = a chip's `remove_text` (taken from the rendered HTML) | 303; the search FakeLLM `calls[-1]` user content contains `Current filters:` **and** the removal phrase (agent receives explicit removal as text); page renders 200 |
| `[WEB-006-refine-keeps]` (U7) | refine turn after a search with applied filters | search FakeLLM call for the refine contains `Current filters: {…prior applied…}` (UI → agent seam; agent semantics are covered by existing unit tests) |
| `[WEB-006-price-off]` (P1) | default `web_config` fixture (`price_list_url` empty) | `GET /` has no «Прайс» link; `GET /dev/price-list` → 404 (no such route — user dropped it 2026-10-12) |
| `[WEB-006-price-url]` (P2) | `WebConfig(..., price_list_url="https://example.com/sheet")` | Header link `href="https://example.com/sheet"` with `target="_blank"` and `rel="noopener noreferrer"`, text «Прайс»; present on `/` **and** on `/results/<unknown>` (404 page) — base template renders without `UndefinedError` |
| `[WEB-006-price-bad-url]` (P3) | `WebConfig(price_list_url="javascript:alert(1)")` and `"ftp://x"` | `pydantic.ValidationError` |
| `[WEB-006-config-file]` (P4) | `load_web_config()` on the real `config/web.yaml` | `price_list_url` present, starts with `https://docs.google.com/spreadsheets/`; no `price_list_path` key (`extra="forbid"` would reject it) |
| `[WEB-006-escape]` (S1) | chip value / facet value containing `<script>` (stub applied value or facet value) | Escaped in `value=`, `data-append=`, `data-remove-phrase=` attributes and text; no raw `<script>` |

Helper hint: FakeLLM records requests in `FakeLLMClient.calls`; reuse `tests/web/conftest.py` builders (`build_client`, `classify_turn`, scripted search turns). Add new scripts to `conftest.py` rather than duplicating.

## Commands

```bash
source scripts/dev/env.sh
uv run --locked pytest tests/web/ -q
uv run --locked ruff check src/api src/web tests/web
uv run --locked mypy src/api src/web
scripts/dev/check.sh
```

`check.sh` EXIT 1 only on pre-existing `dev/eval/report.py` mypy → record and accept; anything else in `src/` or `tests/web/` = FAIL.

## Static checks (self-review of the diff, report in test file)

- No changes under `src/agent/`, `src/llm/`, `src/catalog/`, `config/agent.yaml`, `config/llm/` (`git diff --stat`).
- No `|safe`, no inline `style=` / `on*=` in touched templates; no CDN / external `<script src>`; `pyproject.toml` / `uv.lock` unchanged.

## HITL checklist (`manuals/manual_testing.md`, real LLM, user-run)

1. JS **on**: «процессор Intel» → clarify; click two facet values → both appended to the field; no turn until Submit; one Submit → one turn.
2. JS **off** (DevTools → Disable JavaScript, reload): click a facet value → turn sent immediately as «{label}: {value}», page 200.
3. e040: «процессор Ryzen 5» → «только до 15000» → both chips visible; cards match both filters.
4. Chip «×» with JS → `убери фильтр «…»` appended; Submit → that chip disappears, others stay; trace `applied` matches chips. Without JS → same in one click.
5. Cancel the **last** remaining chip → `applied={}`; the agent may re-classify / return clarify for the whole category. **Accepted behaviour** (user 2026-10-12): record the outcome; not a UI bug, no agent ticket.
6. Header «Прайс» opens the Google Sheet in a new tab; cross-check 2–3 agent cards (name, price, availability) against the price list.

## Report / VERIFIED

- Write `agent_docs/reports/test_fix_006.md`: cases, commands, exit codes, the intentional `[WEB-clarify-button]` rewrite, HITL status (pass / skipped).
- Append `TEST_PASS` / `TEST_FAIL` for fix_006 to `agent_docs/progress/stage_3.md`.

## Out of scope

- Results table / card cap / enrich spot-check → final gate of `tester_fix_005.md` (after Pack C).
- Live provider tests; Playwright; deploy exposure of the price link.

---

## Amendment A1 (2026-10-12) — selection block only while the latest reply is `clarify`

Status: **READY** (@Planner). Pair with `fix_006.md` § Amendment A1. Start on `fix_006 A1 READY_FOR_TEST` in `agent_docs/progress/stage_3.md`.
DEF-006-1 closes as **expected behaviour** (user decision 2026-10-12): after `results` the next query is a new search, so the UI must not offer chips / «×». This is a contract change, not a weakening — say so in the report.

### Rewrites (intentional)

| Test | Change |
|---|---|
| `test_web_006_chip_remove_post_after_results` (DEF-006-1) | Rename to `test_web_006_selection_hidden_after_results` → `[WEB-006-hidden-after-results]` (A1-1). Same setup (`script_search_turns(stub, [_TURN2, …])`, first turn = `results` with `{brand, price}`). Assert on `GET /`: no chip buttons (`_parse(...).chip_buttons() == []`), no `data-filters-compose`, no `applied-filters__remove`, no «Уже учтено», no `selection-status`, no «фильтры пока не заданы»; facets absent. JSON `reply.applied == _TURN2` (agent unchanged — UI hides). Then a typed second query (e.g. «процессор AMD») posts 303 and the **classifier** FakeLLM gets a call for it (new search after results), the search call has no `Current filters:` block. Drop the `_assert_chip_removal_reaches_agent` call for this case. |
| `test_web_006_chips_eq_applied_and_markup` (U4/U5/U7) | Page after turn 1 (`clarify`, `{brand}`): chip labels == keys of `reply.applied` (as now). Page after turn 2 (`results`): **zero** chips and no `selection-status`. Move the U5 markup assertions (2 chips, one POST form `data-filters-compose`, `type=submit name=text value == data-remove-phrase`, `aria-label` «Убрать фильтр», values `убери фильтр «{brand}: Intel»` / `«Цена: до 15 000»`) to a **clarify** page with two applied keys — e.g. `script_clarify_then_refines(stub, _TURN2, …)` turn 1 (as in `test_web_006_chip_remove_post`). U7 (`Current filters` on the refine call) unchanged. |

All other `[WEB-006-*]` cases keep their assertions (they render chips after `clarify`).

### New cases

| ID | Setup | Expect |
|---|---|---|
| `[WEB-006-hidden-after-results]` (A1-1) | rewrite above | as above |
| `[WEB-006-clarify-then-results-selection]` (A1-2) | `script_clarify_then_results` | after turn 1 (`clarify`): `selection-status` + «Уже учтено» + «×» present; after turn 2 (`results`): all three absent (mirror of `[WEB-004-facets-hide]`, which stays unchanged) |
| `[WEB-006-view-phase-gate]` (A1-3) | direct calls to `api.chat_view.build_applied_filters(tax, state)` and `build_selection_status(...)` with `SessionState(category="cpu", applied={"brand": {"$eq": "Intel"}}, count=5)` and `phase` = `"search"` vs `"classify"` (real taxonomy from the web fixtures) | `phase="search"` → one chip + status line; `phase="classify"` → `[]` and `None` (the state `results` leaves behind) |

### Commands (A1)

```bash
source scripts/dev/env.sh
uv run --locked pytest tests/web/ -q
uv run --locked ruff check src/api src/web tests/web
scripts/dev/check.sh
```

### Report

Append § «Amendment A1» to `agent_docs/reports/test_fix_006.md`: DEF-006-1 → **CLOSED (expected behaviour, user 2026-10-12)**; rewritten tests + new ids; exit codes. Append `TEST_PASS` / `TEST_FAIL` for fix_006 A1 to `agent_docs/progress/stage_3.md`.
