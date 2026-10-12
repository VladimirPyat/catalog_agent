# Stage 3.1 — Deploy (demo on a European server)

Status: DRAFT (2026-10-12, @Planner, Phase A pass 1) — open items marked **OPEN**; no coder/tester instructions until the user closes them.
Masterplan: no roadmap row yet (user 2026-10-12: plan only; @Architect adds the row "by fact" later). Source ticket: `agent_docs/drafts/tickets/s3_1_deploy.md` (+ CR-001 IMP-7 / NICE-4 addendum) and `s3_app_logging.md` (pulled in, user Q20).
Changelog:
- pass 1 (2026-10-12): user answers Q1–Q20 applied; open: Q5 trace route, Q7 JSON API, Q8 CSRF, Q10 quota unit, Q14/Q15 env names, Q18 CI.

## 0. Scope

Goal: the same FastAPI app runs as a public demo on a European VPS in Docker, behind Caddy, with an IP daily quota and the CR-001 deploy-security fixes; the LLM provider is picked at container start (default qwen; switch to the provider named in env if it answers); redeploy by a button in GitHub Actions.

**In scope**

1. Docker image + `compose.yaml` + `Caddyfile` in the project root; `.dockerignore` rewritten.
2. Per-IP daily quota (Moscow day, in-memory, salted IP hash) + header counter in test mode.
3. Message length limit (UI `maxlength` + backend truncation).
4. Pre-start provider probe script + env override of the provider (no YAML edits in the container).
5. Deploy-security: results ownership, cookie `Secure` flag, (OPEN) trace route / JSON API / CSRF, OpenAPI docs off in prod.
6. App logging to stdout (ticket `s3_app_logging.md`, stdout part only; no log file in the container).
7. GitHub Actions workflow «Deploy» (`workflow_dispatch`): SSH → `git pull` → `docker compose up -d --build` → health check.
8. Docs: new `manuals/deploy.md`; updates to `configuration_guide.md`, `architecture.md`, `quickstart.md`, `manual_testing.md`, `index.md`, README link.

**Out of scope**

- Agent / prompts / `config/agent.yaml` behaviour changes (D-028). Mode stays `dual` (user Q16).
- TLS in the first deploy (no domain): HTTP on port 80 first; HTTPS via `<ip>.sslip.io` is a follow-up step inside this stage, after the HTTP deploy works (§ 3.6).
- Trace retention / cleanup script (user Q20: later).
- Moving `openpyxl` / `xlrd` / `alembic` out of main deps (user Q19: keep; no lockfile change).
- Accounts / auth, Postgres, Telegram, persistent sessions.
- Public-shop / intranet hardening → future ticket `drafts/tickets/s3_1_public_hardening.md`.

**Before stage end (checklist, user Q17):** GitHub repo created by the user, `git remote -v` shows `origin`, the server can `git pull` (deploy key), repo secrets for the workflow exist. Stage cannot reach TEST_PASS on item 7 without it.

## 1. Architecture

```
Internet ──HTTP :80 (later HTTPS :443, sslip.io)──► caddy ──► app:8080 (uvicorn, 1 worker, --proxy-headers)
                                                               │
                         entrypoint: probe provider (env) ─────┤
                                                               ├─ QuotaMiddleware/Service (memory, MSK day)
                                                               ├─ routes (HTML / JSON) → ChatService → handle_turn
                                                               └─ volume: data/traces/
```

- One uvicorn worker is a hard constraint: sessions, results snapshots, and the quota counter are process memory. Restart / redeploy resets all three (accepted, user Q11).
- Client IP: uvicorn `--proxy-headers --forwarded-allow-ips=<caddy network>`; only Caddy's `X-Forwarded-For` is trusted. The app port is **not** published on the host — only Caddy's 80/443.

## 2. Items

### 2.1 Docker / compose / Caddy (user Q2, Q3, Q4, Q19)

- Root files: `Dockerfile`, `compose.yaml`, `Caddyfile`, `.dockerignore`; entrypoint `scripts/deploy/entrypoint.sh` (new subfolder under `scripts/`, @Coder tree).
- Dockerfile, two stages:
  - **builder**: `python:3.12-slim` + `uv` (pinned image tag/version), `uv sync --locked`, then `alembic upgrade head` + `python -m dev.catalog_build import` from tracked `data/catalog_ready/*.csv` → `data/db/catalog.db`. (DB is gitignored; CSVs are tracked; `dev/` is used only here.)
  - **runtime**: `python:3.12-slim`, `uv sync --locked --no-dev` (all main deps kept, user Q19), copies `src/`, `config/`, `alembic/` + `alembic.ini`, `scripts/deploy/`, built `catalog.db`; no `dev/`, `tests/`, `docs/`, `agent_docs/`, `.env`. Non-root user; `HEALTHCHECK` on `/health`.
- `compose.yaml`: services `app` (`env_file: .env` on the server, volume `./data/traces`, `restart: unless-stopped`, json-file log rotation) and `caddy` (official image, pinned tag, ports 80/443, volumes for Caddy data/config).
- Server prerequisite: Docker present; `docker compose version` must work — install the compose plugin if missing (user, documented in `manuals/deploy.md`).
- Secrets: only in the server `.env` (never baked into the image, never in Actions logs).

### 2.2 Prod config without editing tracked YAML on the server

User concern (Q14): edited YAML on the server conflicts with `git pull`. Rule: **nothing tracked is edited on the server**; prod differences come from env or from a tracked prod file.

- `config/web.prod.yaml` (tracked) selected by env `WEB_CONFIG_PATH` (default `config/web.yaml`). **OPEN Q-B** (alternative: per-key env overrides).
- Prod values: `host 0.0.0.0` inside the container, `show_trace_panel` per Q5, quota settings, `cookie_secure: false` until HTTPS.
- FastAPI `docs_url` / `redoc_url` / `openapi_url` off when `web.openapi_enabled: false` (prod file).

### 2.3 IP daily quota (user Q10–Q12)

Config (`WebConfig`): `daily_requests_per_ip: 20` (0 = unlimited), `quota_free_clarify_turns: 3` (**OPEN Q-A**), `show_quota_counter: false` (true = "test mode", header counter), `quota_timezone: "Europe/Moscow"`.
Env: `QUOTA_IP_SALT` (required when quota > 0 in prod; example line in `.env.example`, user copies into `.env`). Missing salt → fail fast at startup.

- **Unit = one "request" = one search up to results** (user Q10), decided in `src/api` from session state before/after the turn (no agent change):
  - a turn is **charged** when it starts a new request: no active search before the turn (first message, after `results`, after any non-search status), **or** the category changed during the turn (switch = new request → closes the "keep switching categories" loophole);
  - turns inside the same search (clarify answers, chip removal, refine in the same category) are free up to `quota_free_clarify_turns`; the next one is charged as a new request (stops endless free clarify loops);
  - `bad_input` (empty) is never charged; `error` turns: charged (LLM was spent) — **OPEN Q-A**.
- Pre-check before calling the agent: remaining = 0 → no LLM call; HTML banner (Russian) + status 429; JSON 429 `{"detail": …}`. Known edge: a mid-search turn that switches category with remaining 1→0 is allowed and charged after the fact (counter clamps at 0).
- Storage: in-memory dict `{(msk_date, hmac_sha256(salt, ip)): used}`, lock, entries of past days dropped on access. Raw IP never stored or logged.
- UI: header text «Осталось запросов сегодня: N из M» only when `show_quota_counter: true` and quota > 0. **Not** in JSON (user Q12).

### 2.4 Message length (user Q13)

- `max_message_chars: 250` in `WebConfig`; textarea `maxlength`; backend cuts `text[:max]` for HTML and JSON before `ChatService.handle` (no error, user Q13).
- Clarify/chip compose (`clarify_compose.js`) appends text to the textarea → respect the limit there too (truncate, do not block the submit).

### 2.5 LLM provider probe + env override (user Q14, Q15)

Today (code fact): `config/llm/{classify,search,single}.yaml` each say `provider: qwen`, no `model` → `providers.yaml[qwen].default_model` (`qwen-plus`); `src/llm/config.py::load_task_config` reads YAML; `src/llm/factory.py` takes the key from env `api_key_env`. No env override exists.

- Code: `load_task_config` honours env `LLM_PROVIDER` (overrides `provider` of every task; must exist in `providers.yaml`, else fail fast). Model = that provider's `default_model` (user Q15: "list of providers with default models" = `providers.yaml`). Unset env → behaviour identical to today (S4 baseline unaffected; D-028 note in progress).
- Probe: `python -m llm.probe <provider>` (runtime module in `src/llm/`, no import from `tests/`): key set → `/models` lists `default_model` → one short JSON completion within a timeout. Exit 0 = available, 1 = not; prints one line, never the key.
- Entrypoint: if env `LLM_PREFER_PROVIDER` is set and the probe exits 0 → `export LLM_PROVIDER=$LLM_PREFER_PROVIDER`; otherwise log «provider X unavailable, staying on qwen» and continue. Then `exec uvicorn …`.
- Prod model choice from S4 eval: set `default_model` of the winning provider in `providers.yaml` (tracked, via git) — not on the server.

### 2.6 Deploy security (CR-001 IMP-7, NICE-4 + findings)

| # | Item | Plan | Status |
|---|---|---|---|
| S1 | `/results/{token}` readable by anyone with the token | 404 unless cookie `conversation_id` == snapshot owner (user Q6: no sharing) | agreed |
| S2 | Trace panel / `GET /v1/traces/{id}` | `show_trace_panel: false` in prod hides the panel (config only); route stays live unless gated (≈3 lines) | **OPEN Q5** |
| S3 | `POST /v1/chat` + `X-Conversation-Id`, `GET /v1/hints` | flag `json_api_enabled` (prod false → 404) | **OPEN Q7** |
| S4 | CSRF on form POSTs | Origin/Referer == Host check on POST (`/`, `/session/reset`, `/v1/*`) | **OPEN Q8** |
| S5 | Cookie `Secure` | `cookie_secure` flag; false on HTTP, true after sslip.io HTTPS | agreed |
| S6 | `/docs`, `/openapi.json` public | off in prod (`openapi_enabled: false`) | agreed |
| S7 | Unbounded text → token spend | § 2.4 | agreed |
| S8 | Container / host | non-root user, app port not published, only 80/443 (+22) open on the host firewall (manual step in `manuals/deploy.md`) | agreed |

### 2.7 Logging (ticket `s3_app_logging.md`, user Q20)

- `src/core/logging_setup.py`: root config from env `LOG_LEVEL` (default INFO), format with time/level/logger; stdout only (Docker collects; rotation in compose). Called from `create_app`. Optional `LOG_FILE` for local runs per ticket — keep or drop at Phase B.
- Never log keys, raw IPs, or full user text at INFO.

### 2.8 GitHub Actions (user Q17, Q18)

- `.github/workflows/deploy.yml`: `workflow_dispatch` only. Steps: `ssh` (plain OpenSSH in a `run:` step, key from secrets; no third-party SSH action) → `cd $APP_DIR && git pull --ff-only && docker compose up -d --build && curl -fsS http://127.0.0.1/health`.
- Repo secrets: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PATH` (names final in Phase B). Server: read-only deploy key for `git pull`.
- `.github/workflows/ci.yml` (push/PR: `uv sync --locked` + offline gates) — **OPEN Q18**.
- New top-level folder `.github/` (tracked) → `Project folders` row in the `paths-access.mdc` draft in Phase B (user Q2 ✅ pending confirm).

## 3. Files (planned, Phase B will pin)

- Root: `Dockerfile`, `compose.yaml`, `Caddyfile`, `.dockerignore` (rewrite), `.env.example` (+ `QUOTA_IP_SALT=`, `LLM_PREFER_PROVIDER=`, `LOG_LEVEL=`, `WEB_CONFIG_PATH=` commented examples).
- `scripts/deploy/entrypoint.sh`.
- `src/core/logging_setup.py`; `src/llm/config.py` (env override), `src/llm/probe.py` (+ `__main__` entry); `src/api/quota.py`; `src/api/web_config.py`, `src/api/main.py`, `src/api/routes_chat.py`, `src/api/results_store.py`; templates `base.html` / `pages/chat.html`; `static/js/clarify_compose.js`.
- `config/web.yaml` (new keys, local defaults), `config/web.prod.yaml` (new).
- `.github/workflows/deploy.yml` (+ `ci.yml` if Q18 yes).
- Contracts: `chat_api.md` (429 quota, length cut, results ownership, Origin check, JSON flag), `llm_engine.md` (env override + probe) → REFINED in stage 3.1; `contracts/index.md`.
- Manuals: `deploy.md` (new), `configuration_guide.md`, `architecture.md`, `quickstart.md`, `manual_testing.md`, `index.md`, README link.

## 4. Verification (Phase B detail)

- Offline pytest (TestClient + FakeLLM): quota charge rules (new search, same-category clarify free up to N, category switch charged, 0 = unlimited, MSK day rollover with an injected clock, 429 HTML/JSON, counter only in test mode), length cut, results ownership 404, Secure flag, Origin check, OpenAPI off, `LLM_PROVIDER` override + unknown provider fail-fast, probe with a fake transport.
- Static: `docker compose config` on the dev host if Docker is available (no build in the sandbox); `bash -n` on the entrypoint; workflow YAML lint by review.
- HITL on the server (user): build, open `http://<ip>/`, quota counter, 21st request → 429, provider log line, «Deploy» button run, then sslip.io HTTPS + `cookie_secure: true`.
- Run mode note for Phase B: server/Docker steps run by the user; agents stay in sandbox.

## 5. Open items (for the user)

- **Q-A** quota unit details: free clarify turns per request (3?), `error` turns charged or not.
- **Q5** gate `GET /v1/traces/{id}` by the `show_trace_panel` flag (tiny code change) or leave.
- **Q7** JSON API in prod: off by flag (recommended) or on.
- **Q8** CSRF: Origin/Referer check (recommended) / nothing / tokens.
- **Q-B** prod config via tracked `config/web.prod.yaml` + `WEB_CONFIG_PATH` (recommended) or env per key.
- **Q18** add `ci.yml` (checks on every push) — yes/no.
- **Q2** confirm root files + `.github/workflows/`.
