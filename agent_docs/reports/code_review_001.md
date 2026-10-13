# Code review CR-001 — Stages 1–3

| Field | Value |
|---|---|
| **Review-ID** | CR-001 |
| **Date** | 2026-10-11 |
| **Reviewer** | @CodeReviewer |
| **Scope** | Stages 1–3 only (catalog tools, LLM/agent, web ChatService). Stage 0 and Stage 4 out of scope except as dependency context (`lookup`/`cards` consumed by S3). |
| **Verdict** | **PASS_WITH_WARNINGS** |
| **Counts** | CRITICAL: **0** · IMPORTANT: **9** · NICE-TO-HAVE: **5** |
| **BLOCKED** | No — review completed; prior `BLOCKED.md` entry (uv/PyPI) is historical/resolved and unrelated to S1–S3 code. |

## Scope sources

- Plans: `agent_docs/plans/stage_1.md`, `stage_2.md`, `stage_3.md`
- Instructions: `coder_1..3.md`, `tester_1..3.md`
- Contracts: `tools_api`, `taxonomy` (S1), `agent_reply`, `llm_engine` (S2), `chat_api` (S3)
- Code: `src/catalog/`, `src/llm/`, `src/agent/`, `src/api/`, `src/web/`, `src/core/`, `src/db/` (as used by S1–S3)
- Tests / prior reports: `tests/` (read for coverage intent), `agent_docs/reports/test_{1,2,3}*.md`, `bug_00{1..4}.md` (context only; not overwritten)

## Compliance summary (user focus 1)

| Stage | Plan / AC / contracts | Status |
|---|---|---|
| S1 | Four tools + `get_all_filters` / `run_tool` / `tool_schemas`; invalid shape; price + `$in`; ids order | Matches STABLE `tools_api`; `TEST_PASS` (409) |
| S2 | Dual/single, gate, finish, templates, traces, `max_results` annotations, no product invention | Matches refined `agent_reply` / `llm_engine`; `TEST_PASS` after BUG-001 |
| S3 | ChatService, PRG 303, JSON twin, hints, traces, soft cards, cookie session | Matches `chat_api`; `TEST_PASS` after BUG-002..004 |

Architecture boundaries (`src/` ↛ `dev`/`tests`/`scripts`; LLM never writes SQL; products from executor ids) hold. D-028 observed for S3 agent/llm/config trees.

---

## A. CRITICAL findings — fix immediately

None.

No injection vectors found in the reviewed paths (SQLAlchemy bound filters; Jinja `autoescape=True` and no `|safe` on user/catalog text; trace files are day-named under a server-controlled directory; API keys are not logged). No contract-breaking response shapes for the STABLE/REFINED S1–S3 contracts were found in production code. Silent-failure patterns exist (see § B) but do not, on current evidence, corrupt the catalog DB or invent product ids.

---

## B. NON-CRITICAL findings — can defer or ignore

### IMPORTANT

#### IMP-1 — Broad `except Exception` on agent turn maps bugs to public `error` without resetting search memory

| | |
|---|---|
| **Where** | `src/agent/orchestrator.py:353-356` (also `349-352` for `StructuredParseError`) |
| **Criterion** | IMPORTANT — Error handling (review-criteria §6); elevates silent/wide catch |
| **Evidence** | On any unexpected exception, code logs and returns `finish_reply("error")` after only `state.phase = "classify"`. It does **not** call `_reset_for_reclassify`. `finish_reply` snapshots remaining `category` / `applied` / `count` / `clarify_used` / `ids` into `AgentReply.state`, which `ChatService` persists (`chat_service.py:176`). |
| **Impact** | Public `error` replies can carry stale search fields; UI status line / applied chips may show leftovers until the next successful `disposition=ok` path (which does reset in `_after_classifier`, lines 508–514). Programming bugs are indistinguishable from provider failures. |
| **Fix hint** | On both error paths, call `_reset_for_reclassify(state)` (or clear the same fields) before `finish_reply`. Prefer catching transport/`StructuredParseError` only; let unexpected exceptions propagate to the API layer (generic 500) after logging, or re-raise after building a safe reply. |

#### IMP-2 — Trace write failure is swallowed; reply still advertises `trace_id`

| | |
|---|---|
| **Where** | `src/agent/orchestrator.py:334-337` |
| **Criterion** | IMPORTANT — Error handling; contract `agent_reply` success check “every user turn has one JSONL trace line” |
| **Evidence** | `write_trace` `OSError` → `logger.exception` then return reply with `trace_id` unchanged. `GET /v1/traces/{id}` then 404. |
| **Fix hint** | Surface a trace flag in reply/trace summary, or fail the turn as `error` when audit write fails in non-test environments; at minimum include `trace_write_ok: false` in the JSONL attempt / logs metric. |

#### IMP-3 — Soft-fail card enrichment swallows all exceptions as empty cards

| | |
|---|---|
| **Where** | `src/api/cards_enrich.py:26-37` |
| **Criterion** | IMPORTANT — Error handling |
| **Evidence** | `ImportError` / `LookupError` → `[]` is intentional (S3 soft-fail). Bare `except Exception: logger.exception; return []` also hides DB/engine/programming failures: UI shows “карточка недоступна” while ids exist. |
| **Fix hint** | Keep soft-fail for `ImportError` and `LookupError`. For other exceptions, re-raise or return a structured enrich error the route can log at error level and optionally banner; do not treat all failures as “ticket missing”. |

#### IMP-4 — Results snapshot re-query failures fall back silently to truncated card lists

| | |
|---|---|
| **Where** | `src/api/chat_view.py:255-262`; consumer `routes_chat.py:165-180` stores `count=assistant.count` |
| **Criterion** | IMPORTANT — Error handling / data presentation integrity |
| **Evidence** | `find_product_ids` any `Exception` → log + fallback to ≤ chat-cap cards/products, while snapshot `count` remains the full assistant count. Pagination can claim many rows while only a short fallback list exists. |
| **Fix hint** | On re-query failure, either omit the results-table link, or store `count=len(rows)` and set an explicit `incomplete: true` for the template. |

#### IMP-5 — `db_price_range` logs and continues on any exception

| | |
|---|---|
| **Where** | `src/api/chat_view.py:85-96` |
| **Criterion** | IMPORTANT — Error handling |
| **Evidence** | Broad `except Exception` at **info** level; status line omits price bounds with no operator-visible error. Masks filter/validation/DB issues as “no price”. |
| **Fix hint** | Catch expected validation/`ValueError` only; log unexpected at `exception` and optionally omit bounds without retrying empty filters unless that fallback is documented. |

#### IMP-6 — `config/agent.yaml` `availability_order` is not applied on the agent tool path

| | |
|---|---|
| **Where** | `src/agent/config.py:27-29`; `src/catalog/tools.py:64-69` / `run_tool` → `executor.get_products` (default only); contrast `routes_chat.py:171` which **does** pass agent order for the results table |
| **Criterion** | IMPORTANT — Quality/config (review-criteria §7); S1→S2 carry-over “S2 config passes availability_order” |
| **Evidence** | Agent/`run_tool` always uses executor/query defaults. Changing YAML order would affect the HTML results snapshot but not `get_products` ids in the agent reply. |
| **Fix hint** | Thread `availability_order` through `ToolContext` or wrap `get_products` in the orchestrator so `run_tool` / `_ensure_products` use `ctx.config.availability_order`. |

#### IMP-7 — Unauthenticated read of traces (and results tokens) by secret knowledge

| | |
|---|---|
| **Where** | `src/api/routes_chat.py:398-403`, `406-453`; `src/api/traces.py:102-146`; `src/api/results_store.py:57-63` |
| **Criterion** | IMPORTANT — Security (review-criteria §1 soft for MVP; becomes CRITICAL if bound beyond localhost without auth) |
| **Evidence** | S3 explicitly has no auth and `run.sh` binds `127.0.0.1`. Still, any client that learns a `trace_id` (uuid4 hex) or results `token` (128-bit) can fetch summaries/product rows with no conversation check. Results `get` ignores stored `conversation_id`. |
| **Fix hint** | Before non-localhost deploy (ticket `s3_1_deploy`): require cookie/session match for traces/results, or gate behind auth/IP quota. Document that IDs are bearer secrets. |

#### IMP-8 — Clarify facet buttons require JavaScript (conflicts with S3 “JS disabled” gate)

| | |
|---|---|
| **Where** | `src/web/templates/components/clarify_buttons.html:12-16`; `src/web/static/js/clarify_compose.js` |
| **Criterion** | IMPORTANT — Contracts / stage plan compliance (`stage_3.md` / `coder_3.md`: chat must work with JS disabled; clarify = form POST text) |
| **Evidence** | BUG-004 intentionally switched facets to `type="button"` + compose-into-textarea. `<noscript>` warns buttons are inactive. Free-text form still works; facet path does not without JS. |
| **Fix hint** | Provide `<noscript>` fallback forms that POST `text="{label}: {value}"` as originally specified, keep compose UX when JS is present. |

#### IMP-9 — Missing Russian docstrings on public APIs (S3 / agent helpers)

| | |
|---|---|
| **Where** | Module/public symbols with English-only or missing docstrings, e.g. `src/api/chat_view.py` (module + `format_price_rub`, `format_int_grouped`, `clarify_append_text`, `db_price_range`, `build_applied_filters`, `build_clarify_facets`, `load_results_snapshot_rows`, and undocumented `category_label` / `latest_assistant_count` / `rows_from_*`); `src/api/results_store.py` (module + class/method docs); `src/api/chat_service.py:252`; `src/api/routes_chat.py:107,138,412`; `src/agent/orchestrator.py:190,205,233` |
| **Criterion** | IMPORTANT — Quality/docs (review-criteria §7); project invariants: Russian docstrings on public APIs |
| **Evidence** | Catalog/LLM core modules are largely compliant; post-BUG-003/004 API/view helpers and some agent helpers drifted to English. |
| **Fix hint** | Translate public docstrings to Russian; keep identifiers/comments English. |

---

### NICE-TO-HAVE

#### NICE-1 — Transport retries treat all `APIStatusError` as transient

| | |
|---|---|
| **Where** | `src/llm/client.py:20`, `110-122` |
| **Criterion** | NICE — Error handling nuance |
| **Evidence** | 4xx (e.g. 400/401/403) are retried with backoff like 429/5xx, delaying fail-fast. |
| **Fix hint** | Retry only connection/timeout/429/5xx; fail immediately on other 4xx. |

#### NICE-2 — Heavy view/orchestration logic lives in the router module

| | |
|---|---|
| **Where** | `src/api/routes_chat.py:133-193`, `216-264` |
| **Criterion** | NICE — Architecture readability (not a layer skip into `web/` templates) |
| **Fix hint** | Move `_maybe_store_results_table` / page-context assembly into `ChatService` or a dedicated view-service module. |

#### NICE-3 — Unused flat `OptionItem` model

| | |
|---|---|
| **Where** | `src/agent/models.py:52-57` |
| **Criterion** | NICE — Dead code (noted in `agent_reply` open points) |
| **Fix hint** | Remove when convenient; public `options` are executor facet dicts. |

#### NICE-4 — Cookie lacks `Secure` / no CSRF token

| | |
|---|---|
| **Where** | `src/api/routes_chat.py:92-98` |
| **Criterion** | NICE for localhost MVP; pair with deploy ticket |
| **Fix hint** | Set `Secure` behind HTTPS; consider CSRF for form POST when exposing beyond loopback. |

#### NICE-5 — Duplicated default availability order literal in `chat_view`

| | |
|---|---|
| **Where** | `src/api/chat_view.py:245` |
| **Criterion** | NICE — Duplication |
| **Fix hint** | Import `DEFAULT_AVAILABILITY_ORDER` from `catalog.query` (and prefer agent config — see IMP-6). |

---

## Footnotes (linter-owned — not counted)

- Not re-run as part of severity totals. Prior stage reports note occasional `check.sh` EXIT 1 from **Stage 4** `dev/eval/report.py` mypy — outside S1–S3 scope.
- Ruff/mypy/bandit cleanliness for S1–S3 `src/` paths was assumed from `test_1` / `test_2` / `test_3` + bug VERIFIED notes.

## Positive observations

- Validator + `run_tool` never-raise-on-bad-input design matches `tools_api`; invalid shape amendment implemented.
- Agent policy is code-owned (`decide_from_memory`, `annotate_search_thresholds`, `get_products_forbidden`); products only from executor ids.
- LLM factory fail-fast on missing key; transport logs avoid response bodies.
- Trace scrubbing redacts secret-like keys (`traces.py:_scrub`).
- Jinja `StrictUndefined` + autoescape; XSS coverage via WEB-escape.
- ChatService channel key + per-conversation lock with 503 matches locked S3 concurrency choice.

## Next step

Address **IMP-1..IMP-9** via @Coder (suggested order: IMP-1, IMP-6, IMP-3/4/5, IMP-2, IMP-8, IMP-9, IMP-7 with deploy). No CRITICAL → merge/sign-off unblocked from a review-criteria standpoint; treat IMP-1 and IMP-6 as the highest-value follow-ups before broader exposure.

---

## Fix pack opened (append-only)

2026-10-11 — @Planner opened **fix_005** (`agent_docs/instructions/fix_005.md` + `tester_fix_005.md`) for user-approved CR-001 items (IMP-1…6, NICE-1…3/5, IMP-9 scoped). Deferred: IMP-7/NICE-4 → `drafts/tickets/s3_1_deploy.md`; IMP-8 → `drafts/tickets/s3_clarify_noscript_and_ui.md`. Findings above unchanged.

## Final destinations (append-only, 2026-10-13, @Planner)

User decision 2026-10-13: `fix_005` rewritten to an **API-only** scope (2 commits); agent items moved out. Findings above unchanged.

| Item | Destination | State |
|---|---|---|
| IMP-1 error-path memory reset | ticket `drafts/tickets/s4_agent_cleanup_cr001.md` (after deploy, D-028) | open |
| IMP-2 trace write failure → `error` | stage 3.1 logging (parent forwards to the 3.1 planner) | open |
| IMP-3 card enrichment placeholders | `fix_005` commit 1 | INSTRUCTIONS_READY |
| IMP-4 snapshot: API part (no fallback, failure → no link + log) | `fix_005` commit 1 | INSTRUCTIONS_READY |
| IMP-4 snapshot: agent part (full vs public ids) | ticket `s4_agent_cleanup_cr001` | open |
| IMP-5 `db_price_range` narrow catch | `fix_005` commit 1 | INSTRUCTIONS_READY |
| IMP-6 `availability_order` on the agent tool path | ticket `s4_agent_cleanup_cr001` | open |
| IMP-7 traces/results bearer secrets | stage 3.1 deploy (`s3_1_deploy.md`) | open |
| IMP-8 noscript clarify facets | `fix_006` | done |
| IMP-9 Russian docstrings — `src/api/` | `fix_005` commit 2 | INSTRUCTIONS_READY |
| IMP-9 Russian docstrings — `src/agent/` | ticket `s4_agent_cleanup_cr001` | open |
| NICE-1 LLM retry classification | commit `efa325e` | done |
| NICE-2 split `routes_chat.py` | `fix_005` commit 2 | INSTRUCTIONS_READY |
| NICE-3 unused `OptionItem` | ticket `s4_agent_cleanup_cr001` | open |
| NICE-4 cookie `Secure` / CSRF | stage 3.1 deploy (`s3_1_deploy.md`) | open |
| NICE-5 availability order literal in `chat_view` | `fix_005` commit 1 | INSTRUCTIONS_READY |

## Closure (append-only, 2026-10-13)

**CR-001 CLOSED** by user decision 2026-10-13.

- Done in this cycle: IMP-3, IMP-4 (API part), IMP-5, IMP-9 (`src/api/`), NICE-2, NICE-5 — `fix_005` TEST_PASS (`reports/test_fix_005.md`), commits `f743b29` (docs) + `87ea687` (code/tests). IMP-8 — `fix_006`; NICE-1 — `efa325e`.
- Carried over (tracked outside this review, no further CR-001 work):
  - stage 3.1: IMP-2 (forwarded to the 3.1 planner), IMP-7, NICE-4 (`drafts/tickets/s3_1_deploy.md`);
  - agent/eval track after deploy: IMP-1, IMP-4 (agent part), IMP-6, IMP-9 (`src/agent/`), NICE-3 (`drafts/tickets/s4_agent_cleanup_cr001.md`, D-028).
- Related UI work from the same HITL cycle: `fix_008` (commits `0eb3d50`, `59e4d70`).
