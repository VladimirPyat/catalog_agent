# Stage 3.1 — Deploy (demo on a European server)

Status: INSTRUCTIONS_READY (2026-10-13, Phase A ✅ → Phase B). Instructions: `instructions/coder_3_1.md` (app code), `instructions/coder_3_1_deploy.md` (Docker / Caddy / Actions / manuals), `instructions/tester_3_1.md`. Contracts: `chat_api` § Stage 3.1, `llm_engine` § Provider override and probe.
Masterplan: no roadmap row yet (user 2026-10-12: plan only; @Architect adds the row later). Sources: tickets `drafts/tickets/s3_1_deploy.md` (+ CR-001 IMP-7 / NICE-4), `s3_1_no_results_cap.md` (2026-10-13), CR-001 IMP-2 (forwarded 2026-10-13, `reports/code_review_001.md` § Closure).
Changelog:
- pass 1 (2026-10-12): user answers Q1–Q20 applied.
- Phase B (2026-10-13): user ✅ all three confirmations (JSON API off in prod; IMP-2 = startup writability check only; quota counter on in the demo). Detailed rules moved to contracts; § 5 closed. Planning detail: `bad_input` does not reset the loop-cap streak (cap bypass otherwise); `error` keeps the request open (free retry).
- pass 2 (2026-10-13): user answers on the 7 follow-ups (root files ✅, trace route gated, CSRF = Origin check, quota unit = user request up to a shown result incl. empty, no CI, prod config = tracked `config/web.prod.yaml`); re-checked against commits `45f91da`…`b01b3e8`: logging already done (`fix_008`, `src/core/log_setup.py`), routes split (`fix_005`), qwen default model now `qwen-flash`, new ticket `s3_1_no_results_cap.md` merged into the quota design, IMP-2 added.

## 0. Scope

Goal: the same FastAPI app runs as a public demo on a European VPS in Docker behind Caddy, with a per-IP daily request quota, a no-results loop cap, and the CR-001 deploy-security fixes; the LLM provider is picked at container start (default qwen; switch to the provider named in env if it answers); redeploy by a button in GitHub Actions.

**In scope**

1. Docker image + `compose.yaml` + `Caddyfile` + `.dockerignore` (rewrite) in the project root; entrypoint `scripts/deploy/entrypoint.sh`.
2. Prod config file `config/web.prod.yaml` (tracked) selected by env `WEB_CONFIG_PATH`.
3. Per-IP daily quota of **user requests** (Moscow day, in memory, salted IP hash) + header counter in test mode.
4. No-results loop cap (ticket `s3_1_no_results_cap.md`): 4 `clarify` turns in a row → forced best-effort output.
5. Message length limit 250 (UI `maxlength` + backend cut).
6. Provider probe script + env override `LLM_PROVIDER` (no YAML edits on the server).
7. Deploy security: results ownership, trace route gated by `show_trace_panel`, Origin/Referer check on POST, cookie `Secure` flag, OpenAPI docs off, JSON API flag (§ 2.6, S3 pending confirm), trace-dir writability check (IMP-2, § 2.7).
8. GitHub Actions `deploy.yml` (`workflow_dispatch`): SSH → `git pull` → `docker compose up -d --build` → health check.
9. `.env.example`: deploy block (`SITE_ADDRESS`; optional commented `QUOTA_IP_SALT`, `LLM_PREFER_PROVIDER`, `WEB_CONFIG_PATH`); the user copies values into `.env`.
10. Docs: new `manuals/deploy.md`; updates to `configuration_guide.md`, `architecture.md`, `quickstart.md`, `manual_testing.md`, `index.md`, README link.

**Out of scope**

- Agent behaviour / prompts / `config/agent.yaml` changes (D-028); mode stays `dual` (user Q16). The loop cap and quota live in `src/api` around `handle_turn` (eval unaffected).
- App logging — **already done** in `fix_008` (`src/core/log_setup.py`, stderr, `LOG_LEVEL`); 3.1 only passes `LOG_LEVEL` via compose and sets Docker log rotation. File logs: not needed (Docker collects stdout/stderr).
- CI on every push (user: not now). Trace retention / cleanup script (user Q20: later). Moving `openpyxl` / `xlrd` / `alembic` out of main deps (user Q19: keep).
- TLS in the first deploy (no domain): HTTP on port 80 first; HTTPS via `<ip>.sslip.io` is a later step of this stage (§ 2.1).
- Accounts / auth, Postgres, Telegram, persistent sessions → future ticket `drafts/tickets/s3_1_public_hardening.md`.

**Before stage end (checklist, user Q17):** GitHub repo created by the user, `git remote -v` shows `origin`, the server clone can `git pull` (read-only deploy key), repo secrets for `deploy.yml` exist, one successful «Deploy» run. Item 8 cannot reach TEST_PASS without it.

## 1. Architecture

```
Internet ──HTTP :80 (later HTTPS :443, <ip>.sslip.io)──► caddy ──► app:8080 (uvicorn, 1 worker, --proxy-headers)
                                                                     │
                     entrypoint: probe LLM_PREFER_PROVIDER ──────────┤
                                                                     ├─ Origin check (POST)
                                                                     ├─ quota (memory, MSK day) ─┐
                                                                     ├─ loop cap (session)       ├─ around ChatService.handle → handle_turn
                                                                     └─ volume: data/traces/
```

- One uvicorn worker is a hard constraint: sessions, results snapshots, quota counters live in process memory. Restart / redeploy resets all three (accepted, user Q11).
- Client IP: uvicorn `--proxy-headers --forwarded-allow-ips=<caddy network>`; the app port is not published on the host — only Caddy's 80/443.
- uvicorn host/port come from the entrypoint command line (`0.0.0.0:8080` in the container). Fact: `web.yaml host/port` are only logged by `create_app`; `scripts/dev/run.sh` uses `WEB_HOST` / `WEB_PORT`.

## 2. Items

### 2.1 Docker / compose / Caddy (user Q2 ✅, Q3, Q4, Q19)

- Dockerfile, two stages:
  - **builder**: `python:3.12-slim` + `uv` (pinned versions), `uv sync --locked`, `alembic upgrade head`, `python -m dev.catalog_build import` from tracked `data/catalog_ready/*.csv` → `data/db/catalog.db` (the DB is gitignored; `dev/` used only here; `dev.catalog_build.__main__` imports `openpyxl` — available, main deps).
  - **runtime**: `python:3.12-slim`, `uv sync --locked --no-dev`; copies `src/`, `config/`, `alembic/` + `alembic.ini`, `scripts/deploy/`, built `catalog.db`; no `dev/`, `tests/`, `docs/`, `agent_docs/`, `.env`. Non-root user; `HEALTHCHECK` → `/health`.
- `compose.yaml`: `app` (`env_file: .env` on the server, `WEB_CONFIG_PATH=config/web.prod.yaml`, volume `./data/traces`, `restart: unless-stopped`, json-file log rotation) + `caddy` (official image, pinned tag, ports 80 (+443 later), volumes for Caddy data/config).
- `Caddyfile`: `:80 { reverse_proxy app:8080 }` now; later `<ip>.sslip.io { reverse_proxy app:8080 }` (automatic TLS) + `cookie_secure: true` in `web.prod.yaml`. Security headers (`X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`; HSTS only after HTTPS).
- Server: Docker present; check `docker compose version`, install the compose plugin if missing (user, steps in `manuals/deploy.md`); firewall 22/80/443.
- Secrets only in the server `.env` — never in the image, never in Actions logs.

### 2.2 Prod config (user: config file variant)

- `WebConfig` path from env `WEB_CONFIG_PATH` (default `config/web.yaml`); new tracked `config/web.prod.yaml`. Nothing tracked is edited on the server → no conflicts on `git pull`.
- New `WebConfig` keys (local default → prod value):

| key | local `web.yaml` | `web.prod.yaml` |
|---|---|---|
| `daily_requests_per_ip` (0 = unlimited) | 0 | 20 |
| `show_quota_counter` (test mode) | false | true (demo; false later) |
| `quota_timezone` | `Europe/Moscow` | `Europe/Moscow` |
| `max_message_chars` | 250 | 250 |
| `max_clarify_streak` (loop cap) | 4 | 4 |
| `cookie_secure` | false | false → true after sslip.io |
| `openapi_enabled` | true | false |
| `json_api_enabled` | true | false |
| `show_trace_panel` (existing) | true | false |

- Env (not YAML): `QUOTA_IP_SALT` — optional; empty → random salt per process (counters are in memory, reset on restart anyway). User 2026-10-13: the server `.env` needs only API keys (+ `SITE_ADDRESS` later).
- `LLM_PREFER_PROVIDER` defaults to `openai` in `compose.yaml` (`${LLM_PREFER_PROVIDER-openai}`): the container always probes openai first and stays on qwen if it fails; set it in `.env` only to try another provider, or to an empty value to skip the probe.

### 2.3 Quota: one unit = one user request up to a shown result (user 2026-10-13)

Definition (user): a request is the user's search from the first message until a result is shown — products **or an empty result** — not LLM calls (one request may take many LLM calls and retries).

Rules (in `src/api`, per session, from the agent reply; no agent change):
- The session keeps `request_open: bool` (API-side, next to `SessionState`).
- A turn **opens** a request (charged 1) when `request_open` is false. Pre-check before calling the agent: remaining 0 → no LLM call, HTML banner (Russian) + 429; JSON 429 `{"detail": …}`.
- A turn that ends with `clarify` reason `too_many` / `rephrase` keeps the request **open** → the next turn (answer to the question, chip toggle, category switch) is **free**.
- A turn that ends with `results`, `clarify` reason `empty` (empty result shown), forced output of the loop cap (§ 2.4), or a refusal (`out_of_scope`, `category_unsupported`, `multiclass_unsupported`, `abuse_suspect`) **closes** the request; the next turn opens a new one. Whitespace-only text (`bad_input`) is never charged and changes nothing.
- `error` (provider failure): the charge of the opening turn stays; `request_open = True`, so the user's retry is free.
- «Очистить диалог» closes the open request (next message = new request). Empty text → 400 before anything (never charged).
- Abuse bound: an open request can last at most `max_clarify_streak` turns (§ 2.4), so the category-switch loop cannot be used for unlimited free LLM turns.
- Storage: in-memory `{(msk_date, hmac_sha256(QUOTA_IP_SALT, ip)): used}` + lock; past days dropped on access. Raw IP never stored or logged.
- UI: header «Осталось запросов сегодня: N из M» only when `show_quota_counter: true` and the limit > 0. Not in JSON (user Q12).

### 2.4 No-results loop cap (ticket `s3_1_no_results_cap.md`, user 2026-10-13)

- Counter `clarify_streak` per session (API side): +1 for every turn whose reply is `clarify` (any reason, incl. `empty`); reset by `results`, any refusal except `bad_input`, «Очистить диалог»; `error` / `bad_input` leave it unchanged.
- On the `max_clarify_streak`-th (default 4) `clarify` in a row → forced best-effort output: products for the current category + applied filters (first `max_results` in chat + results-table link, as normal results); count 0 or no category → message «начните новый запрос» and reset dialog state. Marked `reason=forced` in the message/trace summary and logged.
- Exact mechanics (re-query via catalog tools from the API, `ChatTurnResult` shape, trace marking without touching `handle_turn`) → `chat_api` contract in Phase B; eval (direct `handle_turn`) unaffected.

### 2.5 Message length (user Q13)

- `max_message_chars: 250`; textarea `maxlength`; backend cuts `text[:max]` for `POST /` and `POST /v1/chat` before `ChatService.handle` (no error). `clarify_compose.js` appends facet phrases to the textarea → truncate there too.

### 2.6 Deploy security (CR-001 IMP-7, NICE-4 + findings) — re-checked on `b01b3e8`

| # | Item | Current code | Plan | State |
|---|---|---|---|---|
| S1 | `/results/{token}` readable by anyone with the token | `routes_results.py` + `ResultsSnapshotStore.get` ignore `conversation_id` | 404 unless cookie `conversation_id` == snapshot owner | agreed (Q6) |
| S2 | `GET /v1/traces/{id}` | always live; `show_trace_panel` hides only the HTML panel | route → 404 when `show_trace_panel: false`; prod false | agreed (Q5) |
| S3 | JSON API `POST /v1/chat` (+ `X-Conversation-Id`), `POST /v1/session/reset`, `GET /v1/hints` | always live; used **only by tests** (web page = HTML forms, no `fetch`; eval calls `handle_turn` directly) | `json_api_enabled` flag → 404; prod false; `/health` stays | agreed (2026-10-13) |
| S4 | CSRF on POST | SameSite=Lax cookie only | Origin (fallback Referer) host must equal request host on `POST /`, `/session/reset`, `/v1/*`; missing both headers → allow (non-browser clients) | agreed (Q8) |
| S5 | Cookie `Secure` | not set (`http_common.set_conversation_cookie`) | `cookie_secure` flag | agreed |
| S6 | `/docs`, `/redoc`, `/openapi.json` | FastAPI defaults on | off when `openapi_enabled: false` | agreed |
| S7 | Unbounded text | none | § 2.5 | agreed |
| S8 | Container / host | — | non-root, app port not published, firewall (manual) | agreed |

### 2.7 Trace write failure (CR-001 IMP-2, forwarded 2026-10-13)

Fact: `orchestrator.py` logs `OSError` from `write_trace` and returns the reply unchanged (contract `agent_reply` documents this). In Docker the realistic cause is an unwritable `data/traces` volume.
Plan (no agent change, D-028): startup check in `create_app` lifespan — create/probe-write `traces_dir`; failure → fail fast with a clear message; the per-turn `logger.exception` is already visible in `docker logs` (fix_008 logging). Turning a failed trace write into `status=error` stays in ticket `s4_agent_cleanup_cr001.md` (agent track). Agreed 2026-10-13.

### 2.8 LLM provider probe + env override (user Q14, Q15)

Code fact: `config/llm/{classify,search,single}.yaml` → `provider: qwen`, no `model` → `providers.yaml` `default_model` (qwen now `qwen-flash`, commit `566e2e1`; openai `gpt-4o-mini`). `load_task_config` reads YAML only; no env override.

- `load_task_config`: env `LLM_PROVIDER` overrides `provider` of every task (must exist in `providers.yaml`, else fail fast); model = that provider's `default_model` (task `model` override ignored when the env is set — only `default_model` is used, so the registry stays the single list). Env unset → identical to today (S4 baseline unaffected; D-028 note in progress).
- `python -m llm.probe <provider>` (runtime module in `src/llm/`, no import from `tests/`): key set → `/models` contains `default_model` → one short JSON completion within a timeout. Exit 0 = available, 1 = not; one log line, never the key.
- Entrypoint: `LLM_PREFER_PROVIDER` set and probe exit 0 → `export LLM_PROVIDER=…`; else log «provider X unavailable, staying on <default>»; then `exec uvicorn …`.
- Prod model from the S4 eval: change `default_model` in `providers.yaml` via git.

### 2.9 GitHub Actions (user Q17, Q18)

- `.github/workflows/deploy.yml`, `workflow_dispatch` only: plain OpenSSH in a `run:` step (key from secrets, no third-party SSH action) → `cd $DEPLOY_PATH && git pull --ff-only && docker compose up -d --build && curl -fsS http://127.0.0.1/health`.
- Secrets: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PATH` (+ `DEPLOY_KNOWN_HOSTS`). Server: read-only deploy key for `git pull`.
- No CI workflow (user 2026-10-13). New tracked folder `.github/workflows/` → `Project folders` row in the `paths-access.mdc` draft (Phase B).

## 3. Files (planned; Phase B pins)

- Root: `Dockerfile`, `compose.yaml`, `Caddyfile`, `.dockerignore`, `.env.example`.
- `scripts/deploy/entrypoint.sh`.
- `src/api/`: `web_config.py` (keys + `WEB_CONFIG_PATH`), `main.py` (openapi flag, traces-dir check, JSON router flag, Origin middleware), `quota.py` (new), `chat_service.py` (request/streak state, loop cap), `routes_html.py`, `routes_json.py`, `routes_results.py`, `results_store.py`, `http_common.py` (Secure), `chat_page.py` (counter); `src/llm/config.py`, `src/llm/probe.py` (new).
- `src/web/templates/base.html` (counter), `pages/chat.html` (`maxlength`), `static/js/clarify_compose.js`.
- `config/web.yaml` (new keys, local defaults), `config/web.prod.yaml` (new).
- `.github/workflows/deploy.yml`.
- Contracts: `chat_api.md` (quota, loop cap, length, results ownership, trace gate, Origin, JSON flag, Secure), `llm_engine.md` (env override + probe) → REFINED in stage 3.1; `contracts/index.md`; `system_design.md` api section.
- Tickets: `s3_1_deploy.md`, `s3_1_no_results_cap.md` → «planned in stage_3_1.md».
- Manuals: `deploy.md` (new), `configuration_guide.md`, `architecture.md`, `quickstart.md`, `manual_testing.md`, `index.md`, README.

## 4. Verification (Phase B detail)

- Offline pytest (TestClient + FakeLLM): quota open/close/free/retry rules, 429 HTML/JSON, no LLM call at 0, 0 = unlimited, MSK day rollover (injected clock), counter only in test mode, salt fail-fast; loop cap at 4 (forced results / «начните новый запрос»), streak reset rules; length cut; results ownership 404; trace route 404 when panel off; JSON API 404 when off; Origin check (foreign → 403, same host / no header → ok); Secure flag; OpenAPI off; `LLM_PROVIDER` override + unknown provider fail-fast; probe with a fake transport; traces-dir check.
- Static: `bash -n` entrypoint; `docker compose config` if Docker is available on the dev host (no build in the sandbox).
- HITL on the server (user): build, open `http://<ip>/`, counter, 21st request → 429, loop cap, provider log line, «Deploy» button run; later sslip.io HTTPS + `cookie_secure: true`.

## 5. Open items

None (all closed 2026-10-13). Rules SSOT → contracts; this plan keeps the decisions and scope.

## 6. Order of work

1. @Coder `coder_3_1.md` (packs A → B → C; app code, offline) → `READY_FOR_TEST` (app).
2. @Coder `coder_3_1_deploy.md` (pack D infra + pack E manuals) — may run right after step 1 in the same session → `READY_FOR_TEST` (deploy).
3. @Tester `tester_3_1.md` (offline tests for A–C, static checks for D, manuals review, HITL rows in `manual_testing.md`) → `TEST_PASS` / `TEST_FAIL`.
4. **User** (HITL, server): create the GitHub repo + `origin`, deploy key, repo secrets; first deploy over HTTP per `manuals/deploy.md`; one successful «Deploy» run; later sslip.io HTTPS + `cookie_secure: true`. Recorded in `progress/stage_3_1.md` as `HITL_DONE`.
