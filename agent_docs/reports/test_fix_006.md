# Test report — S3 UI pack fix_006

Date: 2026-10-12 · Role: @Tester · Spec: `agent_docs/instructions/tester_fix_006.md` · Impl: `fix_006.md` · Contract: `agent_docs/contracts/chat_api.md`.
Run mode: sandbox, offline (FakeLLM TestClient + stdlib `html.parser`). No Playwright, no live LLM.

## Verdict: **TEST_FAIL** (1 defect, DESIGN — agent seam; UI code itself matches the contract)

- IMP-8 noscript facets, JS compose, chip markup, header «Прайс», config validation, escaping — **PASS**.
- Chip «×» removal after a `results` turn does **not** reach the agent with `Current filters` → **FAIL** (DEF-006-1 below).

## Files changed (tests only)

| File | Change |
|---|---|
| `tests/web/test_web_fix006.py` | **New** — `[WEB-006-*]` cases (16 test items incl. parametrized) |
| `tests/web/conftest.py` | + `script_search_turns` (N same-category results turns), + `script_clarify_then_refines` (clarify → refine) |
| `tests/web/test_web_chat.py` | Intentional rewrite of `[WEB-clarify-button]` + `test_web_html_statuses[clarify-too_many]` to the IMP-8 contract; + helper `_clarify_form_html` |

### Intentional rewrite (not a weakening)

`[WEB-clarify-button]` and `[WEB-html-statuses] clarify-too_many` asserted the BUG-004 state (`type="button"`, `value="Бренд: Intel"` absent). CR-001 IMP-8 reverses exactly this. New assertions: `<button type="submit" … name="text" value="Бренд: Intel" data-append="Бренд: Intel">`; no `type="button"` inside the clarify form; `data-clarify-compose`, `<details>`/`<summary>`, `#chat-text`, «Добавьте уточнения» kept; page GETs create no turns. `[WEB-004-facets-hide]` unchanged and green.

## Cases

| ID | Test | Result |
|---|---|---|
| `[WEB-006-noscript-form]` U1 | `test_web_006_noscript_form` | PASS — one `POST /` form with `data-clarify-compose`; every facet `type=submit name=text value==data-append`; `<details>/<summary>`; noscript «…сразу отправляет его как сообщение», no «неактивны» |
| `[WEB-006-noscript-post]` U2 | `test_web_006_noscript_post` | PASS — POST of the button's `name/value` → 303 `/` → results; search LLM got «Бренд: Intel»; clarify markers gone |
| `[WEB-006-js-compose]` U3 | `test_web_006_js_compose` | PASS |
| `[WEB-006-chips-eq-applied]` U4 | `test_web_006_chips_eq_applied_and_markup` | PASS — clarify `{brand}` → refine → results `{brand, price}`; chip labels == keys of `reply.applied` after both turns; «до 15 000» |
| `[WEB-006-chip-remove-markup]` U5 | same + `test_web_006_chips_empty_state` | PASS — one `POST /` form `data-filters-compose` (no clarify marker); `type=submit name=text value=data-remove-phrase="убери фильтр «…»"`, `aria-label` «Убрать фильтр …»; empty `applied` → «фильтры пока не заданы», no chip form |
| `[WEB-006-chip-remove-post]` U6 (chips from a clarify turn) | `test_web_006_chip_remove_post` | PASS — 303; search call user content = `Current filters: {brand, price}` + `убери фильтр «Цена: до 15 000»` |
| `[WEB-006-chip-remove-post]` U6 (chips after a **results** turn) | `test_web_006_chip_remove_post_after_results` | **FAIL** — DEF-006-1 |
| `[WEB-006-refine-keeps]` U7 | in U4 test | PASS — refine search call contains `Current filters: {"brand": {"$eq": "Intel"}}` + user text |
| `[WEB-006-price-off]` P1 | `test_web_006_price_off` | PASS — no «Прайс», `GET /dev/price-list` → 404 |
| `[WEB-006-price-url]` P2 | `test_web_006_price_url` | PASS — `href`, `target=_blank`, `rel="noopener noreferrer"` on `/` and on `/results/<unknown>` (404) |
| `[WEB-006-price-bad-url]` P3 | `test_web_006_price_bad_url[…]` ×4, `test_web_006_price_ok_url[…]` ×3 | PASS — `javascript:alert(1)`, `ftp://x`, relative path, leading space → `ValidationError`; `""`/http/https accepted |
| `[WEB-006-config-file]` P4 | `test_web_006_config_file` | PASS — repo `web.yaml` URL starts with `https://docs.google.com/spreadsheets/`; no `price_list_path` (field absent, `extra="forbid"` rejects it) |
| `[WEB-006-escape]` S1 | `test_web_006_escape` | PASS — `<script>alert(1)</script>` in chip value and facet value: no raw tag, `&lt;script&gt;` present, attributes round-trip (`value`/`data-append`/`data-remove-phrase`) |

## DEF-006-1 — chip «×» after a `results` turn loses the current filters (DESIGN)

- **Expected** (`fix_006.md` Acceptance; `chat_api.md` § Applied chips: «dropping the filter relies on the existing refine rule (`Current filters` + «убери …»)»): posting a chip's `remove_text` reaches the search LLM next to `Current filters: {…}`.
- **Actual:** after a `results` turn `_deliver` sets `state.phase = "classify"` (`src/agent/orchestrator.py` ~l.716). The next turn goes through `_classify_then_search` without `prior_category`, and `_after_classifier` resets `state.applied = {}`. The search LLM receives only `убери фильтр «Цена: до 15 000»` (no `Current filters`); the classifier receives the bare phrase too (likely `out_of_scope` with a real LLM).
- **UI side:** chips (with «×») are still rendered after `results` because `SessionState.applied` survives until the next turn. So the most common place the user sees «×» is exactly where it cannot work. Same root cause hits HITL step 3 (e040) when «процессор Ryzen 5» returns `results` directly (≤ `max_results`): «только до 15000» then starts a fresh search without the brand.
- Test: `tests/web/test_web_fix006.py::test_web_006_chip_remove_post_after_results` — assertion: `removal phrase reached the search LLM without the prior filters: ['убери фильтр «Цена: до 15 000»']`.
- **Not fixable inside fix_006** (D-028 forbids `src/agent/` edits in this pack). Options for @Planner / user: (a) agent: treat a follow-up after `results` in the same category as a refine (keep `applied`, pass `prior_category`) — D-028 → new snapshot + S4 re-baseline; (b) UI: render «×» (or chips) only while `phase == "search"`; (c) accept and document. Required action: @Planner / @BugFixer decision, then @Coder.

## Commands and exit codes

| Command | Exit | Notes |
|---|---|---|
| `uv run --locked pytest tests/web/ -q` | **1** | 57 passed, 1 failed (DEF-006-1) |
| `uv run --locked ruff check src/api src/web tests/web` | 0 | |
| `uv run --locked mypy src/api` | 0 | 10 files. `mypy src/web` not runnable — no `.py` files (templates/static only); used `src/api` instead |
| `scripts/dev/check.sh` | **1** | ruff OK, mypy src+dev OK (61 files; pre-existing `dev/eval/report.py` issue no longer reported), bandit OK (only nosec warnings in `dev/eval/oracle.py`); pytest 584 passed, 1 failed (DEF-006-1), 24 deselected |

## Static checks (diff self-review)

- `git diff --stat -- src/agent src/llm src/catalog config/agent.yaml config/llm pyproject.toml uv.lock src/api/routes_chat.py` → empty. No new routes.
- Touched templates (`base.html`, `clarify_buttons.html`, `price_list_link.html`, `chat.html`): no `|safe`, no inline `style=`, no `on*=` handlers, no external `<script src>` / CDN.
- Coder deviations — accepted: `data-clarify-compose` on the `<form class="clarify">` is exactly the locked design in `fix_006.md` § 1 (not a deviation); `.site-header__link { margin-right: auto }` keeps brand + «Прайс» left and header actions right in the `space-between` flex row — consistent with intent (visual check in HITL step 6).

## HITL (`manuals/manual_testing.md`, real LLM) — **skipped** (user-run)

Not run by @Tester (offline sandbox). Checklist for the user — see `tester_fix_006.md` § HITL items 1–6; note DEF-006-1 affects items 3–4 when the first query returns `results` instead of `clarify`.

## Next step

@Planner / @BugFixer: decide DEF-006-1 (agent refine-after-results vs hide «×» after results vs accept). After the decision → @Coder → re-run `tests/web/` (the failing test is the acceptance check). The rest of fix_006 needs no rework.

---

## Amendment A1 re-test (2026-10-12) — **TEST_PASS**

Scope: `tester_fix_006.md` § Amendment A1; contract `chat_api.md` § Applied chips (status line + «Уже учтено» chips + «×» + empty state only while `SessionState.phase == "search"`, i.e. the latest reply is `clarify`). Implementation under test: `src/api/chat_view.py` `build_selection_status` → `None`, `build_applied_filters` → `[]` unless `phase == "search"`.

**DEF-006-1 → CLOSED (expected behaviour, user 2026-10-12).** After `results` the next query is a new search, so the UI no longer offers chips / «×» there. This is a contract change (A1), not a weakened test: the old assertion (chips with «×» after `results`) contradicts the amended contract and was replaced by the opposite check (block absent), plus the removal-reaches-agent check is kept on every path where chips are still shown.

### Tests (`tests/web/test_web_fix006.py`)

| ID | Test | Change | Result |
|---|---|---|---|
| `[WEB-006-hidden-after-results]` A1-1 | `test_web_006_selection_hidden_after_results` (was `test_web_006_chip_remove_post_after_results`) | Rewritten: turn 1 `results` with `{brand, price}`; `GET /` has no chip buttons, no `data-filters-compose` / `applied-filters__remove` / `data-remove-phrase`, no «Уже учтено», no `selection-status`, no «фильтры пока не заданы», no facets; JSON `reply.applied == {brand, price}` (agent unchanged). Typed «процессор AMD» → 303, classifier gets a new call with that text, search call has no `Current filters:` | PASS |
| `[WEB-006-chips-eq-applied]` U4 + `[WEB-006-refine-keeps]` U7 | `test_web_006_chips_eq_applied_and_markup` | Clarify page: chip labels == `reply.applied` keys + status line; results page: `_assert_selection_hidden`. U7 (`Current filters: {brand}` + «только до 15000» on the refine call) unchanged | PASS |
| `[WEB-006-chip-remove-markup]` U5 | `test_web_006_chip_remove_markup` (new, markup moved from the results page) | Clarify page with `{brand, price}`: 2 chips in one `POST /` form `data-filters-compose` (no clarify marker); `type=submit name=text`, `value == data-remove-phrase`, `aria-label` «Убрать фильтр …»; values `убери фильтр «{brand}: Intel»` / `«Цена: до 15 000»` — same assertions as before | PASS |
| `[WEB-006-chip-remove-post]` U6 | `test_web_006_chip_remove_post` | Helper `_assert_chip_removal_reaches_agent` unchanged in its key part (search call = `Current filters: {brand, price}` + removal phrase); final chip count replaced by: removal turn returns `results` → page `msg--status-results` and selection block hidden | PASS |
| `[WEB-006-chip-remove-post]` U6 (clarify) | `test_web_006_chip_remove_post_clarify` (new) | Removal turn scripted as `clarify/empty` (a 2nd `too_many` is converted to results by the one-clarify budget) → same removal-reaches-agent check + one chip remains, no «Цена» | PASS |
| `[WEB-006-clarify-then-results-selection]` A1-2 | `test_web_006_clarify_then_results_selection` (new) | `script_clarify_then_results`: after `clarify` status line + «Уже учтено» + «×» present; after `results` all absent (`[WEB-004-facets-hide]` unchanged and green) | PASS |
| `[WEB-006-view-phase-gate]` A1-3 | `test_web_006_view_phase_gate[search-1-True]`, `[classify-0-False]` (new) | Direct `build_applied_filters` / `build_selection_status` with real taxonomy from `make_runtime`: `search` → 1 chip (`убери фильтр «…: Intel»`) + «Найдено 5 товаров в категории …»; `classify` → `[]` / `None` | PASS |

All other `[WEB-006-*]` cases (noscript, JS compose, empty state, price link, escaping) unchanged and green.

### Commands and exit codes (A1)

| Command | Exit | Notes |
|---|---|---|
| `uv run --locked pytest tests/web/ -q` | 0 | 63 passed (`test_web_fix006.py`: 23 passed) |
| `uv run --locked ruff check src/api src/web tests/web` | 0 | |
| `scripts/dev/check.sh` | 0 | ruff / mypy / bandit clean (bandit: only nosec warnings in `dev/eval/oracle.py`); pytest 590 passed, 24 deselected |

Static: no `src/agent`, `src/llm`, `src/catalog`, `src/api/routes_chat.py`, `pyproject.toml` / `uv.lock` changes; `tests/unit/`, `tests/integration/` not touched by this re-test.

### Defects

None. HITL (`manuals/manual_testing.md` «После results» item, real LLM) — **pending** (user-run).

### Next step

User HITL per `manual_testing.md`; then fix_006 + A1 commit → fix_007 → fix_005 A/B/C (order per `stage_3.md`).
