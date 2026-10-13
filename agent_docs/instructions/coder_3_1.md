# Coder instructions — stage 3.1, app code (quota, loop cap, security flags, provider override)

Status: **READY** (2026-10-13, @Planner; user ✅ 2026-10-13). Plan: `agent_docs/plans/stage_3_1.md`. Contract SSOT: `agent_docs/contracts/chat_api.md` § Stage 3.1 — public deploy (+ § Config, § Errors), `agent_docs/contracts/llm_engine.md` § Provider override and probe. Tests: `tester_3_1.md`. Infra + manuals: `coder_3_1_deploy.md` (run after this file).
Run mode: sandbox, offline. No new deps (`zoneinfo`, `hmac`, `hashlib` are stdlib), no network, no DB writes. Blocker → `agent_docs/reports/BLOCKED.md`.

## Hard scope

- **Agent frozen (D-028):** no edits under `src/agent/`, `src/llm/prompts/`, `config/agent.yaml`, `config/llm/*.yaml`. The loop cap and quota live in `src/api/`. `src/llm/` changes = only `config.py` (env override) + new `probe.py`.
- No `tests/` edits (Tester). Do not touch `dev/` (incl. `dev/colab_eval/`), `agent_docs/` (except progress append).
- Russian docstrings for new/changed functions (project convention); comments in English only where the code cannot show a constraint.

## Pack A — config, flags, security (commit 1)

Files: `src/api/web_config.py`, `src/api/deps.py`, `src/api/main.py`, `src/api/http_common.py`, `src/api/routes_json.py`, `src/api/routes_results.py`, `src/api/results_store.py`, `src/core/settings.py`, `config/web.yaml`, `config/web.prod.yaml` (NEW).

1. `WebConfig`: add keys exactly as `chat_api.md` § Config (`daily_requests_per_ip: int ≥ 0 = 0`, `show_quota_counter: bool = False`, `quota_timezone: str = "Europe/Moscow"` validated with `ZoneInfo` (invalid → `ValueError`), `max_message_chars: int ≥ 1 = 250`, `max_clarify_streak: int ≥ 0 = 4`, `cookie_secure = False`, `openapi_enabled = True`, `json_api_enabled = True`).
2. Config path: `web_config.py` gets `WEB_CONFIG_ENV = "WEB_CONFIG_PATH"` and `resolve_web_config_path() -> tuple[Path, bool]` (path, explicit). `deps.default_web_config()`: explicit path → `load_web_config(path)` and **no** `FileNotFoundError` swallowing; unset → today's behaviour.
3. `config/web.yaml`: append the new keys with local defaults (quota `0`, counter `false`, flags `true`, `cookie_secure: false`). `config/web.prod.yaml` (NEW, full key set): same values as `web.yaml` except `show_trace_panel: false`, `daily_requests_per_ip: 20`, `show_quota_counter: true`, `openapi_enabled: false`, `json_api_enabled: false`, `cookie_secure: false` (comment: switch to `true` after HTTPS via sslip.io, `manuals/deploy.md`), `host: "0.0.0.0"` (logged only; uvicorn args decide). Keep `price_list_url`.
4. `core/settings.Settings`: add `quota_ip_salt: str = ""` (env `QUOTA_IP_SALT`, `.env` via the existing `env_file`). Never log the value.
5. `main.create_app`: `FastAPI(..., docs_url=None, redoc_url=None, openapi_url=None)` when `openapi_enabled` is false. In `lifespan` after `configure_logging()`: traces-dir check (`mkdir(parents=True, exist_ok=True)`, write + unlink a temp file via `tempfile.NamedTemporaryFile(dir=…)`; `OSError` → `RuntimeError("traces dir is not writable: <path>")`) — skip nothing in tests (TestClient fixtures use writable tmp dirs).
6. `http_common.set_conversation_cookie(response, conversation_id, *, secure: bool)` — update all callers to pass `web_config(request).cookie_secure` (search `set_conversation_cookie(` in `src/api/`).
7. JSON API flag: in `routes_json.py`, `chat_json`, `session_reset`, `hints` start with `if not web_config(request).json_api_enabled: raise HTTPException(404)` via one small helper (no route removal — keeps `create_app` simple). `/health` unaffected.
8. Trace gate: `routes_results.get_trace` → 404 `{"detail": "not found"}` when `show_trace_panel` is false.
9. Results ownership: `ResultsSnapshotStore.get(token, *, conversation_id: str | None)` → `None` unless `conversation_id` matches; `routes_results.results_table` passes `request.cookies.get(COOKIE_NAME)`. Update any other `get(` caller.
10. Origin check (`chat_api.md` § POST origin check): one helper `check_same_origin(request) -> bool` in `http_common.py` + an HTTP middleware registered in `create_app` that applies it to `POST` only and returns 403 (`/v1/*` → JSON `{"detail": "Запрос с другого сайта отклонён."}`, else `PlainTextResponse` with the same text). Compare `urlsplit(origin).netloc` (or Referer netloc) with `request.headers.get("host")` case-insensitively; `Origin: null` → 403; neither header → allow.

## Pack B — quota, loop cap, length cut (commit 2)

Files: `src/api/quota.py` (NEW), `src/api/chat_service.py`, `src/api/deps.py`, `src/api/main.py`, `src/api/routes_html.py`, `src/api/routes_json.py`, `src/api/chat_page.py`, `src/web/templates/base.html`, `src/web/templates/pages/chat.html`, `src/web/static/js/clarify_compose.js`, `src/web/static/css/chat.css`.

1. `quota.py`: `class DailyRequestQuota` with `__init__(*, limit: int, salt: str, timezone: str, clock: Callable[[], datetime] | None = None)`; `client_key(ip: str | None) -> str` (HMAC-SHA256 hex of `ip or "unknown"` with the salt); `try_consume(ip) -> bool`; `remaining(ip) -> tuple[int, int] | None` (None when `limit == 0`); `enabled` property. Thread lock; dict `{(date, key): used}`; drop entries with `date != today` on every access. `class QuotaExceededError(Exception)` with `limit` attribute. Never log IPs or keys.
2. `ChatService.__init__(..., quota: DailyRequestQuota | None = None)` (None → disabled quota object). `deps.make_chat_service` builds it from `WebConfig` + salt = `get_settings().quota_ip_salt` or, when empty, `secrets.token_hex(32)` generated once at app creation (no `RuntimeError`; INFO «quota salt: generated» / «quota salt: from env», never the value) — `chat_api.md` § quota, user 2026-10-13. Tests inject `quota=` directly — keep the parameter public.
3. `_StoredSession`: add `request_open: bool = False`, `clarify_streak: int = 0`.
4. `ChatService.handle(..., client_ip: str | None = None)` — order exactly as `chat_api.md` § Request quota + § No-results loop cap:
   - `EmptyTextError` check (unchanged) → `normalized = text.strip()[: web_config.max_message_chars]` → lock → session → `_apply_filter_removals` → quota step (skip for `normalized == ""`; raise `QuotaExceededError` before `handle_turn`, nothing persisted) → `handle_turn` → loop cap → `request_open` / `clarify_streak` update → existing cards / messages / save.
   - Loop cap in a private method `_apply_loop_cap(stored, reply) -> AgentReply` using `catalog.query.find_product_ids` with `self._session_factory()`; texts, state and logging exactly as the contract; reuse `self._category_label` for `in_category`. Exceptions: catch only `ValueError` and `sqlalchemy.exc.SQLAlchemyError` (log with `logger.exception`, category slug only).
   - `quota_status(client_ip) -> dict | None` public helper for the page (`{"remaining", "limit"}` when enabled and `show_quota_counter`, else `None`).
5. Routes: `routes_html.chat_post` and `routes_json.chat_json` pass `client_ip=request.client.host if request.client else None`; catch `QuotaExceededError` → 429 (HTML: `chat_page_context(..., banner=f"Лимит запросов на сегодня исчерпан ({exc.limit}). Попробуйте завтра.")` rendered with status 429; JSON: `{"detail": same}`); keep cookie handling as in the busy branch. HTML empty-text branch: unchanged.
6. `chat_page.chat_page_context` adds `quota_status` (from the service, using the request IP) and `max_message_chars`. `base.html`: in the header, after the price-list include, `{% if quota_status is defined and quota_status %}<span class="site-header__quota">Осталось запросов сегодня: {{ quota_status.remaining }} из {{ quota_status.limit }}</span>{% endif %}`. `chat.html` textarea: `maxlength="{{ max_message_chars }}"`. `chat.css`: `.site-header__quota` (muted small text, tokens only).
7. `clarify_compose.js` `appendPhrase` (and the refilter auto-phrase path): after composing, cut to `textarea.maxLength` when it is > 0.

## Pack C — provider override + probe (commit 3)

Files: `src/llm/config.py`, `src/llm/factory.py`, `src/llm/probe.py` (NEW), `src/llm/__main__`-style entry: use `python -m llm.probe` (module with `if __name__ == "__main__":`).

1. `config.py`: `LLM_PROVIDER_ENV = "LLM_PROVIDER"`; in `load_task_config`, read the env (strip); when set: validate against `load_providers()` (unknown → `ValueError` naming `LLM_PROVIDER` and the known providers), set `provider=<env>`, `model=None`. Unset → unchanged.
2. `factory.create_client`: one `logger.info("llm task=%s provider=%s model=%s source=%s", …)` (`source` = `env` when `LLM_PROVIDER` is set, else `yaml`).
3. `probe.py`: per `llm_engine.md` § Provider override and probe (argparse: `provider`, `--timeout` float default 20). Use `openai.OpenAI(api_key=…, base_url=…, timeout=…).models.list()` and `OpenAICompatibleClient(..., retries=0)`; prompt `'Reply with JSON only: {"ok": true}'`; `json.loads` → dict. Catch broad `Exception` **only** at the top of `main()` to map to exit 1 with a one-line reason (`type(exc).__name__`); never print the key or response bodies. Do not import `tests`. Return codes 0 / 1 / 2.

## Docs for packs A–C (in the same commits)

- `manuals/configuration_guide.md`: new keys of `web.yaml` (why/when), `web.prod.yaml` + `WEB_CONFIG_PATH`, `QUOTA_IP_SALT`, `LLM_PROVIDER` / `LLM_PREFER_PROVIDER`, how the request quota counts (one search up to a shown result; free clarify answers; 4 clarifications in a row → forced output).
- `manuals/architecture.md`: chat service paragraph (quota, loop cap, security gates), `src/llm/` line (override + probe), project tree: `config/web.prod.yaml`.
- `manuals/agent_scenarios.md`: one short note that `results / forced` and `clarify / forced` come from the chat service loop cap (not the agent).
- `.env.example` is done in `coder_3_1_deploy.md`.

## Expected test fallout (do not edit tests)

- Callers of `ResultsSnapshotStore.get(token)` and `set_conversation_cookie(response, id)` in tests break on the new keyword-only args → listed by Tester as intended rewrites.
- `test_web_*` that render `/results/{token}` without the owner cookie, or POST with a foreign `Origin` — should not exist; any other red → report in progress.
- Text longer than 250 in existing tests would be cut — report if any test fails because of it.

## Verification (record commands + exit codes in progress)

```bash
source scripts/dev/env.sh
uv run --locked ruff check src/
uv run --locked mypy src/
uv run --locked bandit -r src/ -ll
uv run --locked pytest tests/web tests/unit -q
scripts/dev/check.sh
git diff --stat src/agent/ src/llm/prompts/ config/agent.yaml config/llm/   # → empty
PYTHONPATH=src uv run --locked python -m llm.probe nosuchprovider; echo "exit=$?"   # → 2, no traceback
```

Self-check (local, optional, needs a key → user): `scripts/dev/run.sh` with `WEB_CONFIG_PATH=config/web.prod.yaml` shows the counter and no `/docs`.

## Commits (only when the user asks)

1. `stage 3.1 A: prod config path, security flags, results ownership, origin check, traces-dir check`
2. `stage 3.1 B: per-IP request quota, no-results loop cap, message length limit`
3. `stage 3.1 C: LLM_PROVIDER override and llm.probe`

## Handoff

Append `stage 3.1 app READY_FOR_TEST` (files, commands + exit codes, red list) to `agent_docs/progress/stage_3_1.md`, then continue with `coder_3_1_deploy.md`.
