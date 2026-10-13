# Tester instructions — stage 3.1 (deploy: quota, loop cap, security gates, provider override, deploy files)

Status: **READY** (2026-10-13, @Planner; user ✅ 2026-10-13). Pair with `coder_3_1.md` + `coder_3_1_deploy.md`. Start on `stage 3.1 deploy READY_FOR_TEST` in `agent_docs/progress/stage_3_1.md` (packs A–C may be tested earlier on `stage 3.1 app READY_FOR_TEST`).
Contract SSOT: `agent_docs/contracts/chat_api.md` § Stage 3.1 — public deploy (+ § Config, § Errors); `agent_docs/contracts/llm_engine.md` § Provider override and probe.

Run mode: sandbox / offline (TestClient + FakeLLM, `monkeypatch`, injected clocks, `caplog`). No Docker, no live LLM, no network, no new deps. Server checks are HITL rows for the user in `manuals/manual_testing.md`.

Write scope: `tests/web/`, `tests/unit/` (+ `tests/web/conftest.py` fixtures). New files: `tests/web/test_web_stage31.py`, `tests/unit/test_quota.py`, `tests/unit/test_llm_override_probe.py`, `tests/unit/test_deploy_files.py`. Never edit `src/`, `config/`, deploy files to go green.

Report: `agent_docs/reports/test_3_1.md` (cases PASS/FAIL, rewritten tests + reason, commands + exit codes, defects, HITL status). Append `stage 3.1 TEST_PASS` / `TEST_FAIL` to `agent_docs/progress/stage_3_1.md`.

## Intended rewrites (not weakening)

- Calls `ResultsSnapshotStore.get(token)` → `get(token, conversation_id=…)`; `set_conversation_cookie(resp, id)` → `secure=` kw. Results-table tests must send the owner cookie (TestClient keeps cookies — usually no change).
- Any existing test text > 250 chars → keep the scenario, assert on the cut text, list it.
Everything else red → defect.

## Fixtures

- `build_client(...)` gains optional `web_config` overrides and `quota=` (a `DailyRequestQuota` with a fake clock). Helper `make_quota(limit, clock)`; clock = mutable `datetime` holder in `Europe/Moscow`.
- Recorder on `api.chat_service.handle_turn` (as in fix_008) to count agent calls.
- Script builders from `conftest.py` (`script_results`, `script_clarify_too_many`, `script_clarify_empty`, `script_out_of_scope`, `script_error`, `script_clarify_then_refines`, `multi_turn_classify`); add a builder for N `clarify too_many` turns in a row (category switches) if missing.

## A — config, flags, security (`test_web_stage31.py`)

| ID | Setup | Expect |
|---|---|---|
| `[S31-cfg-path]` | `monkeypatch.setenv("WEB_CONFIG_PATH", <tmp yaml>)` → `default_web_config()`; missing file path | values from the tmp file; missing explicit file → `FileNotFoundError` (not silent defaults); env unset → `config/web.yaml` |
| `[S31-cfg-prod]` | `load_web_config("config/web.prod.yaml")` | `daily_requests_per_ip == 20`, `show_quota_counter`, not `show_trace_panel`, not `openapi_enabled`, not `json_api_enabled`, `max_message_chars == 250`, `max_clarify_streak == 4`; `config/web.yaml` has quota `0` and both API flags `true` |
| `[S31-cfg-validate]` | bad `quota_timezone`, negative `daily_requests_per_ip` / `max_clarify_streak`, `max_message_chars: 0` | `ValidationError` |
| `[S31-openapi]` | `openapi_enabled` false / true | `/docs`, `/redoc`, `/openapi.json` → 404 / 200 |
| `[S31-json-off]` | `json_api_enabled: false` | `POST /v1/chat`, `POST /v1/session/reset`, `GET /v1/hints` → 404, `handle_turn` not called; `/health` 200; HTML `POST /` works |
| `[S31-trace-gate]` | results turn, then `GET /v1/traces/{id}` with `show_trace_panel` false / true | 404 / 200; page has no trace panel when false |
| `[S31-results-owner]` | results turn with table (client A) → token; client B (fresh cookies) `GET /results/{token}`; no cookie; client A | B → 404 «missing» page; no cookie → 404; A → 200 rows |
| `[S31-cookie-secure]` | `cookie_secure` true / false; `GET /`, `POST /`, `POST /session/reset`, `POST /v1/chat` | every `set-cookie: conversation_id` has / lacks `Secure`; HttpOnly + SameSite=lax always |
| `[S31-origin]` | `POST /` with `Origin: http://evil.example`; `Origin: null`; `Referer: http://evil.example/x` (no Origin); `Origin` equal to the TestClient host; no headers; same for `/session/reset`, `/v1/chat` | foreign / null → 403 (HTML paths text, `/v1/*` JSON `detail`), `handle_turn` not called; same host / no headers → normal |
| `[S31-origin-get]` | `GET /` with foreign `Origin` | 200 (GET not checked) |
| `[S31-traces-dir]` | `create_app(traces_dir=<read-only dir>)` (chmod 0o500; skip if running as root) and enter lifespan | `RuntimeError` mentioning the dir |

## B — quota, loop cap, length (`test_web_stage31.py`, `tests/unit/test_quota.py`)

Unit (`DailyRequestQuota`):

| ID | Expect |
|---|---|
| `[S31-q-unit-limit]` | limit 2: two `try_consume` True, third False; `remaining` (0, 2) |
| `[S31-q-unit-zero]` | limit 0: always True, `remaining` None, nothing stored |
| `[S31-q-unit-day]` | consume to 0 at 23:59 MSK; clock → 00:01 MSK next day → True again; entries of the old day gone (inspect internal size or `remaining`) |
| `[S31-q-unit-tz]` | 21:30 UTC = 00:30 MSK next day → counts on the MSK date |
| `[S31-q-unit-hash]` | `client_key` is 64 hex, differs for two IPs and for two salts, never contains the IP; `None` ip → stable key |
| `[S31-q-unit-thread]` | 20 threads × `try_consume` with limit 10 → exactly 10 True |

HTTP (limit 2 unless stated; counter on):

| ID | Script | Expect |
|---|---|---|
| `[S31-q-results]` | 2 × results requests, 3rd message | 3rd → 429 page with «Лимит запросов на сегодня исчерпан (2)»; `handle_turn` called twice; history unchanged by the 3rd |
| `[S31-q-clarify-free]` | clarify too_many → answer → results (one request), then results, then 3rd | first two requests use 2 units over 3 turns; 3rd new request → 429 |
| `[S31-q-empty-closes]` | clarify empty → next message | next message is a new request (charged) |
| `[S31-q-refusal]` | out_of_scope, out_of_scope, 3rd | 3rd → 429 |
| `[S31-q-error]` | error turn → retry (results) | one unit for both turns |
| `[S31-q-open-at-zero]` | limit 1: clarify too_many (uses 1) → answer | answer allowed (request open) even though remaining is 0 |
| `[S31-q-whitespace]` | `"   "` via `/v1/chat` with limit 1, then a real request | whitespace → `bad_input`, not charged; real request allowed |
| `[S31-q-reset]` | clarify too_many → «Очистить диалог» → message | message charged (new request) |
| `[S31-q-json]` | exhausted, `POST /v1/chat` | 429 JSON `detail`; JSON responses never contain a quota field |
| `[S31-q-ip]` | two clients with different `client` addresses (TestClient `client=(host, port)` or patch `request.client`) | independent counters |
| `[S31-q-counter]` | `show_quota_counter` true → `GET /` shows «Осталось запросов сегодня: 2 из 2», after one request «1 из 2»; counter off or limit 0 → no `site-header__quota`; results page has no counter | as stated |
| `[S31-q-salt]` | `daily_requests_per_ip > 0`, empty `QUOTA_IP_SALT` (no injected quota) → app starts | quota works (counter decreases); INFO «quota salt: generated»; salt value absent from logs; with `QUOTA_IP_SALT=x` → «quota salt: from env» |
| `[S31-q-log]` | `caplog` over a full run | no raw client IP and no key hash in any record |

Loop cap (`max_clarify_streak` 4):

| ID | Script | Expect |
|---|---|---|
| `[S31-cap-forced-results]` | 4 × clarify too_many in a row (switching categories) with stub catalog count > 0 for the last category | 4th reply `status=results`, `reason=forced`, message with «Уточнения не помогли сузить выбор» and the category label, products ⊂ `find_product_ids` order, cards rendered, state `phase=classify`; next message charged as a new request; streak reset (another 3 clarify do not force) |
| `[S31-cap-forced-empty]` | same, last category count 0 (or no category) | `status=clarify`, `reason=forced`, «Начните, пожалуйста, новый запрос», state reset (category None) |
| `[S31-cap-reset-results]` | clarify, clarify, results, clarify, clarify, clarify | no forced reply |
| `[S31-cap-bad-input]` | clarify ×3, whitespace, clarify | 5th turn forced (whitespace does not reset) |
| `[S31-cap-off]` | `max_clarify_streak: 0`, 6 clarify | never forced |
| `[S31-cap-db-error]` | `find_product_ids` patched to raise `SQLAlchemyError` | forced clarify «новый запрос», `logger.exception` record, no 500 |
| `[S31-cap-log]` | caplog | one INFO `loop_cap forced` record, conv id ≤ 8 chars, no filter values |
| `[S31-cap-eval]` | call `agent.orchestrator.handle_turn` directly 5 × clarify | never `reason=forced` (cap lives only in ChatService) |

Length:

| ID | Expect |
|---|---|
| `[S31-len-html]` | `GET /` textarea `maxlength="250"` |
| `[S31-len-cut]` | `POST /` and `/v1/chat` with 400 chars → agent receives exactly the first 250 (recorder) |
| `[S31-len-js]` | `clarify_compose.js` contains a `maxLength` cut (static check) |

## C — provider override + probe (`tests/unit/test_llm_override_probe.py`)

| ID | Expect |
|---|---|
| `[S31-llm-env]` | `LLM_PROVIDER=openai` → `load_task_config` for classify/search/single: provider `openai`, `model is None`; `resolve_model` = `providers.yaml` openai `default_model`; temperature/retries/prompt unchanged |
| `[S31-llm-unset]` | env unset / blank → exactly the YAML values (provider `qwen`) |
| `[S31-llm-unknown]` | `LLM_PROVIDER=nope` → `ValueError` mentioning `LLM_PROVIDER` and known providers |
| `[S31-llm-log]` | `create_client` with a fake key env → INFO line with `source=env` / `source=yaml`; no key value in records |
| `[S31-probe-ok]` | patch `openai.OpenAI(...).models.list` and `OpenAICompatibleClient.complete` (fake JSON `{"ok": true}`) → `main(["openai"])` returns 0; stderr one line `ok` |
| `[S31-probe-fail]` | missing key / model not listed / complete raises / non-JSON content → 1 each; no traceback; key value never printed (set a recognisable fake key and assert absent from stdout+stderr) |
| `[S31-probe-usage]` | unknown provider / no args → 2 |
| `[S31-probe-imports]` | `src/llm/probe.py` does not import `tests` (static `rg`) |

## D — deploy files (static, `tests/unit/test_deploy_files.py`)

| ID | Expect |
|---|---|
| `[S31-d-compose]` | `compose.yaml` parses; `app` has no `ports`, has `env_file: .env`, `WEB_CONFIG_PATH: config/web.prod.yaml`, named volume on `/app/data/traces`, log rotation; `caddy` publishes 80 and 443, mounts `Caddyfile` read-only |
| `[S31-d-docker]` | `Dockerfile` has 2 `FROM`, `uv sync --locked --no-dev`, `alembic upgrade head` + `dev.catalog_build import` in the builder, `USER` non-root, `HEALTHCHECK`, `ENTRYPOINT` = `scripts/deploy/entrypoint.sh`; runtime stage copies no `dev/` / `tests/` |
| `[S31-d-entry]` | `bash -n` passes (subprocess); file is executable; contains `--workers 1`, `--proxy-headers`, `exec uvicorn`, `llm.probe`, `LLM_PREFER_PROVIDER` |
| `[S31-d-ignore]` | `.dockerignore` excludes `.env`, `.git`, `tests`, `docs`, `agent_docs`, `data/db`, `data/traces`, `dev/colab_eval`; does **not** exclude `src`, `config`, `dev`, `data/catalog_ready`, `uv.lock` |
| `[S31-d-workflow]` | `.github/workflows/deploy.yml` parses; trigger only `workflow_dispatch`; `permissions.contents == read`; no `uses:` other than none / `actions/*`; references the 5 `DEPLOY_*` secrets; contains `git pull --ff-only` and `docker compose up -d --build` |
| `[S31-d-secrets]` | no file among Dockerfile / compose / Caddyfile / workflow / entrypoint contains `sk-` or an `*_API_KEY=` with a value |
| `[S31-d-envexample]` | `.env.example` has `SITE_ADDRESS=` (empty) and commented lines for `QUOTA_IP_SALT`, `LLM_PREFER_PROVIDER`, `WEB_CONFIG_PATH`; `compose.yaml` `app.environment` has `LLM_PREFER_PROVIDER: ${LLM_PREFER_PROVIDER-openai}` (no colon: unset → openai, explicit empty → probe skipped) |

## Manuals review (report only, no edits to manuals except `manual_testing.md`)

- `manuals/deploy.md` exists, Russian, covers: compose plugin check/install, firewall, GitHub remote + deploy key + secrets + «Deploy» button, `.env` (API keys + `SITE_ADDRESS`; salt and provider are automatic, optional overrides explained), first HTTP run, sslip.io HTTPS + `cookie_secure`, logs/traces, troubleshooting. Linked from `manuals/index.md`, `README.md`, `quickstart.md`. Tree in `architecture.md` lists `Dockerfile` / `compose.yaml` / `Caddyfile`, `scripts/deploy/`, `.github/workflows/`. Gaps → defects for @Coder.

## HITL — add to `manuals/manual_testing.md` (section «Деплой (этап 3.1)», user runs)

1. Local: `WEB_CONFIG_PATH=config/web.prod.yaml scripts/dev/run.sh` → counter «Осталось запросов сегодня: 20 из 20»; `/docs` 404; trace panel hidden; a clarify answer does not decrease the counter; results decreases it.
2. Server, first run over HTTP per `manuals/deploy.md`: `docker compose up -d --build` succeeds; `docker compose ps` healthy; log line `entrypoint: using provider …` or `staying on config default`; `http://<ip>/` works; the app port 8080 is not reachable from outside.
3. Quota on the server: 21st request → banner «Лимит запросов…»; next day (MSK) the counter is back to 20 (or after `docker compose restart app` — counters reset).
4. Loop cap: switch categories 4 times without results → forced output.
5. Results link opens in the same browser, not in a private window (ownership).
6. **User action — stage-end gate:** GitHub repo + `origin` configured, deploy key on the server, 5 `DEPLOY_*` secrets set, one green Actions «Deploy» run (link in the run notes).
7. Later: `SITE_ADDRESS=<ip>.sslip.io` + `cookie_secure: true` → HTTPS works, cookie has `Secure`.

Mark rows not run by the user as «skipped (user)» in the report; TEST_PASS of the offline part does not require them, but the stage closes only after row 6 (`HITL_DONE` in progress, written by the user/parent).

## Regression

```bash
source scripts/dev/env.sh
uv run --locked pytest tests/web tests/unit -q
uv run --locked ruff check tests/
scripts/dev/check.sh
git diff --stat src/agent/ src/llm/prompts/ config/agent.yaml config/llm/   # → empty (D-028)
```

All must exit 0.
