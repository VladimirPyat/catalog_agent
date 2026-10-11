# Test report: Stage 3 (web chat)

**Verdict:** PASS  
**Date:** 2026-10-11 (initial FAIL); retest 2026-10-11 after BUG-002  
**Instructions:** `agent_docs/instructions/tester_3.md`  
**Progress tag:** `TEST_PASS`  
**Bug:** `agent_docs/reports/bug_002.md` → **VERIFIED**

## Scope

HTTP + HTML surface over `ChatService` → `handle_turn` with **FakeLLM** + stubbed catalog tools. No Playwright. No live LLM gate.

Cards ticket (`catalog.cards.cards_by_ids`): already **TEST_PASS** (`agent_docs/reports/test_3_cards.md`); module **present** in this env (soft-fail `LookupError` → `cards=[]` on fake ids).

## Tests added

| Path | Role |
|---|---|
| `tests/web/conftest.py` | FakeLLM runtime + `create_app` TestClient fixtures; facet-shaped `get_options` stub |
| `tests/web/test_web_chat.py` | All WEB-* TEST-IDs from tester_3 |

HITL: `manuals/manual_testing.md` filled with concrete checklist (live LLM is human; not required for offline TEST_PASS).

## Offline results by TEST-ID (retest after BUG-002)

| ID | Result | Notes |
|---|---|---|
| WEB-health | PASS | `/health` → `{"status":"ok"}` |
| WEB-cookie | PASS | first `GET /` sets `conversation_id` |
| WEB-json-bad-empty | PASS | empty `""` → HTTP 400, no traceback |
| WEB-json-bad-input | **PASS** | whitespace → HTTP 200, `reply.status=bad_input` (CRITICAL-2 closed) |
| WEB-json-abuse | PASS | JSON object + base64 → `abuse_suspect` |
| WEB-json-oos | PASS | `out_of_scope` + message + ChatTurnResult keys |
| WEB-json-cat-unsup | PASS | `category_unsupported` |
| WEB-json-multi | PASS | `multiclass_unsupported` |
| WEB-json-clarify-empty | PASS | `clarify` / `empty` |
| WEB-json-clarify-too-many | PASS | `clarify` / `too_many` + facet options |
| WEB-json-results | PASS | products ids; cards soft-fail `[]` |
| WEB-json-error | PASS | `error`, HTTP 200, no traceback |
| WEB-html-prg | **PASS** | 303 → GET shows user + assistant (CRITICAL-1 closed) |
| WEB-html-statuses (8 params) | **PASS** | each status renders in HTML body |
| WEB-html-bad-input-banner | PASS | empty HTML POST → 400 banner |
| WEB-clarify-button | **PASS** | facet button posts `text="{label}: {value}"` |
| WEB-hints | PASS | categories always; filters after search/clarify |
| WEB-reset | PASS | new cookie; empty history |
| WEB-trace | PASS | matching id 200; bogus 404 |
| WEB-escape | **PASS** | `<script>` escaped in HTML |
| WEB-history | **PASS** | two turns visible on GET `/` |

**Suite count (web only, retest):** 28 passed, 0 failed.

## Commands (retest)

```text
source scripts/dev/env.sh
uv run --locked pytest tests/web/ -q --tb=line
# 28 passed in 0.76s  EXIT 0

scripts/dev/check.sh
# lint: All checks passed
# typecheck: Success (48 source files)
# bandit: ok
# tests: 496 passed, 24 deselected
# CHECK_EXIT: 0
```

## CRITICAL retest (BUG-002)

| Finding | Status | Evidence |
|---|---|---|
| CRITICAL-1 — StrictUndefined / missing `last_trace.category` crashes `GET /` after turn | **CLOSED** | WEB-html-prg, WEB-html-statuses, WEB-clarify-button, WEB-escape, WEB-history all PASS; `read_trace_summary` fills `_SUMMARY_KEYS`; template uses `.get()` |
| CRITICAL-2 — `bad_input` unreachable via HTTP (EmptyTextError on whitespace) | **CLOSED** | WEB-json-bad-input PASS (200 + `bad_input`); WEB-json-bad-empty still 400 for `""`; HTML empty still 400 banner |
| Related — `hints.html` `facet.values` → `dict.values` | **CLOSED** | clarify/search HTML paths PASS (`facet.get('values')`) |

## Cards module

Present (`from catalog.cards import cards_by_ids`). Results path with fake product ids → `LookupError` → soft-fail `cards=[]`; HTML page renders after turn (no longer blocked by CRITICAL-1).

## HITL

**Skipped** (no live keys / browser run in this offline gate). Checklist remains in `manuals/manual_testing.md`. HITL does not block `TEST_PASS`.

## Prior FAIL (kept for audit)

Initial run (before BUG-002): 13 failed / 15 passed; CHECK_EXIT 1 (483 passed, 13 failed, 24 deselected). See git history / bug_002 for details. CRITICAL findings were handed to @BugFixer; both closed on retest.

## Out of scope / clean

- No edits under `src/agent/`, `src/llm/`, prompts, `config/agent.yaml`, `config/llm/` for this gate (D-028).
- Live agent pack not re-run (S2).
- Playwright not used.
- Tests not weakened; only docstring on WEB-json-bad-input updated to match fixed contract.

---

## BUG-003 retest (2026-10-11)

**Verdict:** PASS — bug_003 **VERIFIED**  
**Instructions:** `agent_docs/instructions/fix_003.md`  
**Progress tag:** `TEST_PASS` / `BUG-003 VERIFIED`

### Tests extended

| Path | Change |
|---|---|
| `tests/web/conftest.py` | price-range facets; `script_results(count=…)`; optional `results_store` |
| `tests/web/test_web_chat.py` | WEB-003-* acceptance; history newest-first + JSON chrono; clarify `<details>`; clear label/PRG |
| `tests/unit/agent_testlib.py` | `products_found(..., count=)` so truncated totals keep agent `count` |

### WEB-003 TEST-IDs

| ID | Result |
|---|---|
| WEB-003-palette | PASS |
| WEB-003-layout | PASS |
| WEB-003-clear | PASS |
| WEB-003-price-hint | PASS |
| WEB-003-card-price | PASS |
| WEB-003-results | PASS |
| WEB-003-results-ttl | PASS |
| WEB-003-traces | PASS |
| Prior WEB-* (adapted) | PASS |

**Suite count (web only):** 36 passed, 0 failed.

### Commands

```text
source scripts/dev/env.sh
uv run --locked pytest tests/web/ -q --tb=short
# 36 passed in ~2.1s  EXIT 0

uv run --locked mypy src/
# Success: no issues found in 38 source files  EXIT 0

uv run --locked pytest tests/ -q -m "not live"
# 531 passed, 24 deselected in ~29s  EXIT 0

scripts/dev/check.sh
# lint: All checks passed
# typecheck: FAIL — dev/eval/report.py:343-344 (_fmt_num arg-type) — S4 pre-existing, out of BUG-003 scope
# CHECK_EXIT: 1 (mypy only; no src/api|web regressions)
```

### CRITICAL

None for BUG-003 / `src/api`|`src/web`.

### Next

Stage sign-off / @CodeReviewer if required. S4 mypy in `dev/eval/report.py` remains for eval owners.

---

## BUG-004 retest (2026-10-11)

**Verdict:** PASS — bug_004 **VERIFIED**  
**Instructions:** `agent_docs/instructions/fix_004.md`  
**Progress tag:** `TEST_PASS` / `BUG-004 VERIFIED`

### Tests extended

| Path | Change |
|---|---|
| `tests/web/conftest.py` | `script_clarify_then_results`; `build_client(runtime=…, session_factory=…)` |
| `tests/web/test_web_chat.py` | clarify compose buttons; selection-status; WEB-004 facets-hide / JS / card-cap / snapshot pagination |

### WEB-004 TEST-IDs

| ID | Result |
|---|---|
| WEB-clarify-button (adapted) | PASS — `type=button` + `data-append`, no per-value POST |
| WEB-003-price-hint (adapted) | PASS — `selection-status` + category + price + applied chips |
| WEB-004-facets-hide | PASS |
| WEB-004-js | PASS |
| WEB-004-card-cap | PASS |
| WEB-004-snapshot | PASS (>20 rows, pages 1–3) |
| Prior WEB-* | PASS |

**Suite count (web only):** 40 passed, 0 failed.

### Commands

```text
source scripts/dev/env.sh
uv run --locked pytest tests/web/ -q --tb=short
# 40 passed in ~2.3s  EXIT 0

uv run --locked mypy src/api/
# Success: no issues found in 10 source files  EXIT 0

uv run --locked pytest tests/ -q -m "not live"
# 537 passed, 24 deselected in ~29s  EXIT 0

scripts/dev/check.sh
# lint: All checks passed
# typecheck: FAIL — dev/eval/report.py:343-344 (_fmt_num arg-type) — S4 pre-existing, out of BUG-004 scope
# CHECK_EXIT: 1 (mypy only; no src/api|web regressions)
```

### CRITICAL

None for BUG-004 / `src/api`|`src/web`.

### Next

Stage sign-off / @CodeReviewer if required. S4 mypy in `dev/eval/report.py` remains for eval owners.
