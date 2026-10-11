# Tester instructions — Stage 3 (web chat)

Status: **INSTRUCTIONS_READY** (2026-10-11, Phase A ✅). Plan → `agent_docs/plans/stage_3.md`. Contracts → `chat_api`, `agent_reply`. Start when progress shows `READY_FOR_TEST`.

Run mode: default **sandbox** (offline TestClient + FakeLLM). No Playwright. No new dependencies. Live browser checks are **HITL** in `manuals/manual_testing.md` (fill and run yourself or with the user); they are not a pytest gate. Stay on Allowlist + sandbox — **no Auto-review** required for the automated gate. Optional local `run.sh` + qwen for HITL needs network/`all` only if you run live LLM outside pytest.

## Testing scope (frozen)

S2 already proved the agent control-flow. **S3 does not re-run the live LLM pack as a gate.**

S3 verifies the **HTTP + HTML surface** over `ChatService` → `handle_turn` with **FakeLLM** (and stubbed or real catalog tools as needed for scripted statuses):

| Layer | Assert |
|---|---|
| Health | `GET /health` → 200 `{"status":"ok"}` |
| Session | cookie `conversation_id` set; reset clears history/state; new id |
| JSON chat | `POST /v1/chat` returns `{reply, cards, messages, hints}`; empty text → 400 |
| HTML | `GET /` 200; `POST /` with form `text` → **303** to `/`; page shows history |
| Statuses | each public `AgentReply.status` renders in HTML **and** appears in JSON `reply.status` |
| Clarify | facet buttons submit `text="{label}: {value}"` (same path as free text) |
| Hints | `GET /v1/hints` / page sidebar: categories always; filters when search phase |
| Trace | after a turn, `GET /v1/traces/{trace_id}` 200 with matching id; unknown → 404 |
| Cards | if `catalog.cards` present: cards non-empty when products non-empty; if absent: page still 200 with id placeholder (soft-fail) |
| Security | user/catalog strings with `<script>` are escaped in HTML; no stack traces in JSON/HTML errors |
| Agent baseline | no requirement to edit agent; if coder changed forbidden trees → FAIL and report |

**Out of S2/S3 automated scope:** Playwright; Telegram; deploy rate limits; app file logging ticket; live HTTP smoke as a pytest gate; deep catalog oracle (S1); eval dataset (S4).

## Automated suite (`tests/web/`)

Implement under `tests/web/` with FastAPI `TestClient`. Parse HTML with **stdlib** `html.parser` (or `html.unescape` + string/contains checks) — **no** BeautifulSoup/Playwright.

### Fixtures

- `create_app` seam from coder: inject `AgentRuntime` built like `tests/unit/agent_testlib.py` (FakeLLM + stubbed `run_tool` / mini taxonomy). Prefer importing helpers from `tests/unit/agent_testlib.py` rather than duplicating.
- Isolated `traces_dir` under tmp path; isolated in-memory session store per test.
- Do **not** require real provider keys for the offline gate.

### Required cases (suggested TEST-IDs)

| ID | Case |
|---|---|
| WEB-health | `/health` ok |
| WEB-cookie | first `GET /` sets `conversation_id` |
| WEB-json-bad-empty | empty JSON text → 400 |
| WEB-json-bad-input | whitespace / gate → `reply.status == bad_input` (200) |
| WEB-json-abuse | JSON-object or base64-like text → `abuse_suspect` |
| WEB-json-oos | FakeLLM classify out_of_scope → status + message present |
| WEB-json-cat-unsup | category_unsupported |
| WEB-json-multi | multiclass_unsupported |
| WEB-json-clarify-empty | clarify + reason empty |
| WEB-json-clarify-too-many | clarify + reason too_many + non-empty options facets |
| WEB-json-results | results + products ids; cards soft/hard as available |
| WEB-json-error | FakeLLM / forced error path → `error`, HTTP 200 |
| WEB-html-prg | form POST → 303 → GET shows user text + assistant message |
| WEB-html-statuses | parametrize critical statuses appear in HTML body (message text or status marker) |
| WEB-clarify-button | HTML contains form/button that posts `text` matching `{label}: {value}` for a facet |
| WEB-hints | after search-phase session, hints.filters non-empty (or documented empty if options empty) |
| WEB-reset | after a turn, reset → messages empty / phase classify |
| WEB-trace | turn → `trace_id` → GET summary 200; bogus id 404 |
| WEB-escape | inject `<script>alert(1)</script>` via FakeLLM message or user text → escaped in HTML |
| WEB-history | two turns → both visible on GET `/` within max_history |

Cover **every** public status at least once in JSON; HTML may parametrize a representative subset **plus** clarify buttons + results cards/placeholders if full matrix is heavy — but masterplan exit says “per status”: prefer full JSON matrix + HTML for each status (parametrized).

### Commands

```bash
source scripts/dev/env.sh
scripts/dev/check.sh
# or focused:
uv run --locked pytest tests/web/ -q
```

## HITL (`manuals/manual_testing.md`)

1. Complete the stub left by @Coder: concrete steps, expected UI checks, 3–5 queries from `agent_docs/drafts/stage_2_live_queries.md` (or simpler Russian queries).
2. Run with `scripts/dev/run.sh` when the user wants a live pass (needs DB + qwen key). Record pass/fail notes in `agent_docs/reports/test_3.md` (HITL section). HITL failure does not block `TEST_PASS` if automated suite is green **unless** a clear product bug is confirmed — then `TEST_FAIL` with repro.

## Report

Write `agent_docs/reports/test_3.md`:

- offline `tests/web/` results by TEST-ID;
- whether cards module was present;
- HITL section (done / skipped / issues);
- required @Coder actions on FAIL.

Append to `agent_docs/progress/stage_3.md`: `TEST_PASS` / `TEST_FAIL` / `BLOCKED`.

## Out of scope

- Editing `src/` or `config/` to force green.
- Adding Playwright or other deps.
- Live `@pytest.mark.live` agent pack (already S2).
- Implementing lookup/cards/logging/deploy tickets.
