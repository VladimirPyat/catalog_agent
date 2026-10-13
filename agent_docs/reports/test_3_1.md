# Test report — stage 3.1 (deploy: quota, loop cap, security gates, provider override, deploy files)

Date: 2026-10-13 · Role: @Tester · Spec: `agent_docs/instructions/tester_3_1.md` · Contracts: `chat_api.md` § Stage 3.1, `llm_engine.md` § Provider override and probe.
Trigger: `stage 3.1 app READY_FOR_TEST` + `stage 3.1 deploy READY_FOR_TEST` in `agent_docs/progress/stage_3_1.md`.

## Verdict

**TEST_PASS (offline part).** All packs A–D green, regression gates exit 0, D-028 diff empty. No CRITICAL/MAJOR defects. Minor observations below (no fix required for sign-off).
Stage closes only after the user's HITL row 6 (GitHub + deploy key + secrets + one green «Deploy» run) → `HITL_DONE` in progress.

Run mode: sandbox, offline (TestClient + FakeLLM with the real orchestrator, stubbed catalog tools, injected quota clock, `caplog`/`capsys`). No Docker, no live LLM, no network, no installs.

## Commands and exit codes

| Command | Exit | Result |
|---|---|---|
| `uv run --locked pytest tests/web tests/unit -q` | 0 | 464 passed, 1 skipped |
| `uv run --locked ruff check tests/` | 0 | All checks passed |
| `scripts/dev/check.sh` | 0 | lint ok · mypy ok (71 files) · bandit ok (only pre-existing `nosec` warnings in `dev/eval/oracle.py`) · 834 passed, 1 skipped, 24 deselected (live) |
| `git diff --stat src/agent/ src/llm/prompts/ config/agent.yaml config/llm/` | 0 | empty (D-028 holds) |
| `rg -n "tests\|from dev\|import dev" src/llm/probe.py` | 1 | no matches ([S31-probe-imports]) |

Baseline before writing new tests (after the one intended rewrite): 331 passed in `tests/web tests/unit`.

Skipped (1): `test_traces_dir_readonly` — the sandbox runs as uid 0, `chmod 0o500` does not block root. The same check runs green in `test_traces_dir` (traces dir under a regular file → `OSError` → `RuntimeError` naming the path).

## Rewritten / changed existing tests

| Test | Change | Reason |
|---|---|---|
| `tests/web/test_web_fix005.py::test_fix005_snap_ok` | `store.get(token)` → `store.get(token, conversation_id=<client cookie>)`; added `store.get(token, conversation_id="someone-else") is None` | intended rewrite (new keyword-only owner argument); expected red listed by @Coder |
| `tests/web/conftest.py` | `build_client(..., quota=, monkeypatch=, client=)`; `QuotaClock`, `make_quota(limit, clock)`; builders `script_clarify_streak(stub, categories, first_in_search=)` (N clarify/too_many with category switches — in `search` phase the dual path first runs a refine search, a finish without `search_with_filters` triggers re-classify) and `chain_scripts(*scripts)` | fixtures required by the instruction; no existing behaviour changed |

No test text > 250 chars needed changes; no other reds.

## New test files and case map

`tests/web/test_web_stage31.py` (85 cases), `tests/unit/test_quota.py` (7), `tests/unit/test_llm_override_probe.py` (29), `tests/unit/test_deploy_files.py` (13). All PASS except the one root-skip above.

### A — config, flags, security

| ID | Test | Result |
|---|---|---|
| S31-cfg-path | `test_cfg_path` (tmp file, missing explicit file → `FileNotFoundError`, relative `config/web.prod.yaml` from project root, unset / blank → `config/web.yaml`) | PASS |
| S31-cfg-prod | `test_cfg_prod` | PASS |
| S31-cfg-validate | `test_cfg_validate` ×6 (bad tz, empty tz, negative quota / streak, `max_message_chars: 0`, unknown key) | PASS |
| S31-openapi | `test_openapi` ×2 | PASS |
| S31-json-off | `test_json_off` (3 routes 404, agent not called, `/health` 200, HTML `POST /` works) | PASS |
| S31-trace-gate | `test_trace_gate` ×2 (404/200 + no `<details class="trace">` when off) | PASS |
| S31-results-owner | `test_results_owner` (owner 200; other client, forged cookie, no cookie → 404 «Результаты недоступны») | PASS |
| S31-cookie-secure | `test_cookie_secure` ×2 over `GET /`, `POST /`, `POST /session/reset`, `POST /v1/chat` | PASS |
| S31-origin | `test_origin` ×32 (8 header cases × `/`, `/session/reset`, `/v1/chat`, `/v1/session/reset`; foreign/null/foreign-port/foreign-referer → 403 text or JSON `detail`, agent not called, no cookie; same origin / same referer / case-insensitive / no headers → normal) + `test_origin_reset_keeps_session` | PASS |
| S31-origin-get | `test_origin_get` | PASS |
| S31-traces-dir | `test_traces_dir` PASS; `test_traces_dir_readonly` SKIP (root) | PASS |

### B — quota

| ID | Test | Result |
|---|---|---|
| S31-q-unit-limit / zero / day / tz / hash / thread | `test_quota.py` (+ `test_q_unit_multi_day`: only the current day is kept) | PASS |
| S31-q-results | `test_q_results` (429 page text, agent called twice, history unchanged) | PASS |
| S31-q-clarify-free | `test_q_clarify_free` (clarify → answer → results = 1 unit) | PASS |
| S31-q-empty-closes | `test_q_empty_closes` | PASS |
| S31-q-refusal | `test_q_refusal` | PASS |
| S31-q-error | `test_q_error` (error + retry = 1 unit) | PASS |
| S31-q-open-at-zero | `test_q_open_at_zero` (counter «0 из 1», answer still allowed) | PASS |
| S31-q-whitespace | `test_q_whitespace` (JSON `bad_input` not charged; HTML blank → 400) | PASS |
| S31-q-reset | `test_q_reset` | PASS |
| S31-q-json | `test_q_json` (429 JSON `detail`; no `quota*` key in chat / hints JSON) | PASS |
| S31-q-ip | `test_q_ip` (two `TestClient(client=…)` peers, independent counters) | PASS |
| S31-q-counter | `test_q_counter`, `test_q_counter_hidden` ×2, `test_q_counter_results_page` (real `/results/{token}` and 404 page without counter) | PASS |
| S31-q-salt | `test_q_salt` ×3 (unset / empty → «quota salt: generated», `QUOTA_IP_SALT=x` → «from env»; quota works; generated and env salt absent from logs) | PASS |
| S31-q-log | `test_q_log` (no raw IP, no HMAC key in any record) | PASS |
| deviation: rejection restores removals | `test_q_reject_keeps_filters` (429 with `remove_filter=brand` leaves `applied` intact) | PASS |

### B — loop cap and length

| ID | Test | Result |
|---|---|---|
| S31-cap-forced-results + S31-cap-log | `test_cap_forced_results` (4th reply `results/forced`, text + «Накопители», products in `find_product_ids` order, same `trace_id`, cards rendered, `phase=classify`, request closed, next message charged, streak reset; one INFO `loop_cap forced`, conv ≤ 8 chars, no filter values) | PASS |
| S31-cap-forced-results (table) | `test_cap_forced_table` (card cap 10, results snapshot token, «Открыть все 30») | PASS |
| S31-cap-forced-empty / S31-cap-db-error | `test_cap_forced_empty` ×2 (count 0 / `OperationalError` → `clarify/forced`, «новый запрос», state reset, one `logger.exception`, no 500), `test_cap_no_category` | PASS |
| S31-cap-reset-results | `test_cap_reset_results` | PASS |
| S31-cap-bad-input | `test_cap_bad_input` | PASS |
| S31-cap-off | `test_cap_off` | PASS |
| S31-cap-eval | `test_cap_eval` (orchestrator alone, 5 clarify, never `forced`) | PASS |
| S31-len-html / len-cut / len-js | `test_len_html`, `test_len_cut` ×2, `test_len_cut_after_strip`, `test_len_js` | PASS |

### C — provider override + probe

| ID | Test | Result |
|---|---|---|
| S31-llm-env | `test_llm_env` ×3 tasks | PASS |
| S31-llm-unset | `test_llm_unset` ×9 (unset / "" / spaces × 3 tasks → `qwen`, `qwen-flash`) | PASS |
| S31-llm-unknown | `test_llm_unknown`, `test_llm_unknown_via_factory` | PASS |
| deviation: `providers_path` kwarg | `test_llm_providers_path_kwarg` (override validated against the given registry) | PASS |
| S31-llm-log | `test_llm_log` ×2 (one INFO line `source=env|yaml`, key absent) | PASS |
| S31-probe-ok | `test_probe_ok`, `test_probe_timeout_arg`, `test_probe_models_prefix` (SDK client built with `timeout` + `max_retries=0` and reused by `complete`) | PASS |
| S31-probe-fail | `test_probe_fail` ×6 (missing key, model not listed, `/models` raises with key in message, complete raises, non-JSON, JSON list → 1; one line; no traceback; fake key never printed) | PASS |
| S31-probe-usage | `test_probe_usage`, `test_probe_cli_usage_subprocess` (real `python -m llm.probe nosuchprovider` → 2) | PASS |
| S31-probe-imports | `test_probe_imports` + `rg` | PASS |

### D — deploy files (static)

| ID | Test | Result |
|---|---|---|
| S31-d-compose | `test_d_compose` (+ `${HTTP_PORT:-80}:80`, `${HTTPS_PORT:-443}:443`, caddy waits for `service_healthy`) | PASS |
| S31-d-docker | `test_d_docker` (2 app stages + uv image stage; `uv sync --locked --no-dev --no-install-project`; alembic + import in builder; runtime copies no `dev/`/`tests/`/`docs/`/`.env`; non-root `USER app`; HEALTHCHECK; ENTRYPOINT; `PYTHONPATH=/app/src`) | PASS |
| S31-d-entry | `test_d_entry` (`bash -n`, exec bit, required tokens) + `test_d_entry_behaviour` ×4 (stub `python`/`uvicorn`: probe ok → `LLM_PROVIDER=openai` exported; probe fail / empty / unset → not exported, right log line) | PASS |
| S31-d-ignore | `test_d_ignore` | PASS |
| S31-d-workflow | `test_d_workflow` (only `workflow_dispatch`, `contents: read`, no third-party actions, 5 secrets, `git pull --ff-only`, `docker compose up -d --build`, `StrictHostKeyChecking=yes`, no `${{ }}` inside the quoted heredoc) + `test_d_workflow_scripts_parse` (both `run:` blocks and the remote script pass `bash -n`) | PASS |
| S31-d-secrets | `test_d_secrets` | PASS |
| S31-d-envexample | `test_d_envexample` (`SITE_ADDRESS=`; commented `HTTP_PORT`, `HTTPS_PORT`, `QUOTA_IP_SALT`, `LLM_PREFER_PROVIDER`, `WEB_CONFIG_PATH`; compose `LLM_PREFER_PROVIDER: ${LLM_PREFER_PROVIDER-openai}`) | PASS |
| extra | `test_d_caddyfile` (`{$SITE_ADDRESS::80}`, `reverse_proxy app:8080`, compose default `:80`) | PASS |

## Coder deviations — verified

| Deviation | Verdict |
|---|---|
| `load_task_config(..., providers_path=)` | OK — factory passes its registry; override validated against it (`test_llm_providers_path_kwarg`, `test_llm_unknown_via_factory`). |
| `llm.probe` swaps `OpenAICompatibleClient._client` for an SDK client with `timeout` + `max_retries=0` | OK functionally (`test_probe_ok` asserts the bounded client is the one `complete` uses). Relies on a private attribute — see OBS-2. |
| Quota rejection restores that turn's filter removals | OK — matches «no history change» (`test_q_reject_keeps_filters`). |
| `PYTHONPATH=/app/src` absolute (builder `/app/src:/app`) | OK — healthcheck / `compose exec` independent of cwd; `PROJECT_ROOT` = `/app` from `src/core/settings.py`. |
| Builder `uv sync --locked --no-dev --no-install-project` | OK — no build-system in `pyproject.toml`; all imports used by `dev.catalog_build import` (pydantic, sqlalchemy, yaml, openpyxl) are main deps; tracked `data/catalog_ready/*.csv` are the only input. Real build = HITL. |
| HEALTHCHECK `--start-period=90s` | OK — covers the probe (default 20 s × 2 requests) + startup. |
| `deploy.yml` passes `DEPLOY_PATH` as a `printf %q` arg to `bash -s`, quoted heredoc, `StrictHostKeyChecking=yes` | OK — scripts parse; no expression interpolation in the remote script. |
| User decisions: optional salt (INFO «quota salt: generated»), `${LLM_PREFER_PROVIDER-openai}`, caddy `${HTTP_PORT:-80}` / `${HTTPS_PORT:-443}`, final `.env.example` | OK — all asserted. |

## Defects

None blocking (no CRITICAL / MAJOR / MINOR requiring a fix before sign-off).

Observations (NICE, optional for @Coder / a later ticket):

- **OBS-1 (NICE, docs)** `manuals/deploy.md:52-57` (§3 «GitHub и клон») — no explicit reminder that the stage 3.1 files (`Dockerfile`, `compose.yaml`, `Caddyfile`, `scripts/deploy/`, `.github/workflows/`, `config/web.prod.yaml`, `src/api/quota.py`, `src/llm/probe.py`, …) are still uncommitted locally and must be committed before `git push`, otherwise the server clone has no deploy files. Added as a pre-condition note in `manual_testing.md` § «Деплой (этап 3.1)».
- **OBS-2 (NICE, code)** `src/llm/probe.py:61-62` — `client._client = raw` sets a private attribute of `OpenAICompatibleClient`; if the client's internals change, the probe would silently fall back to an SDK client without timeout. Option later: a `timeout` / `max_retries` parameter on `OpenAICompatibleClient` (`client.py` was out of scope this stage).
- **OBS-3 (NICE, code)** `src/api/chat_service.py:224-231` — the quota unit is consumed before `handle_turn`; an unexpected exception inside the turn (generic 500) keeps the charge while `request_open` stays `False`. Contract does not cover this path; acceptable for the demo.
- **OBS-4 (NICE, docs)** `manuals/deploy.md:39-48` — when `HTTP_PORT`/`HTTPS_PORT` are overridden, the firewall step (§2 item 3) should open those ports instead of 80/443.

## Manuals review

| Item | Status |
|---|---|
| `manuals/deploy.md` exists, Russian | OK |
| Compose plugin check / install | OK (§2.1) |
| Firewall | OK (§2.3; OBS-4) |
| GitHub remote + deploy key + 5 secrets + «Deploy» button + reading the log | OK (§3, §6) |
| Server env file: API keys + `SITE_ADDRESS`; salt / provider automatic; optional overrides explained; `scp` + `chmod 600`; `up -d` vs `restart` | OK (§4) |
| First HTTP run + expected log lines | OK (§5) |
| sslip.io HTTPS + `cookie_secure` order + HSTS caution | OK (§7) |
| Logs / traces | OK (§9) |
| Troubleshooting | OK (§10) |
| Links: `manuals/index.md`, `README.md`, `manuals/quickstart.md` | OK |
| `manuals/architecture.md` tree lists `Dockerfile`, `compose.yaml`, `Caddyfile`, `scripts/deploy/`, `.github/workflows/` + deploy paragraph | OK |

## HITL (`manuals/manual_testing.md` § «Деплой (этап 3.1)», added by @Tester)

| Row | Status |
|---|---|
| 1 Local prod config (`WEB_CONFIG_PATH=config/web.prod.yaml`) | skipped (user) |
| 2 Server first run over HTTP | skipped (user) |
| 3 Quota on the server (21st request, next day / restart) | skipped (user) |
| 4 Loop cap live | skipped (user) |
| 5 Results link ownership in the browser | skipped (user) |
| 6 **Stage-end gate:** GitHub + `origin`, deploy key, 5 `DEPLOY_*` secrets, one green «Deploy» run | skipped (user) — required for stage close (`HITL_DONE`) |
| 7 Later: sslip.io HTTPS + `cookie_secure: true` | skipped (user) |

## Notes

- A shell command of mine that merely named the local secrets file (a `git check-ignore -v` on it) was denied by the secret-path hook; not retried. The deploy files themselves were confirmed not git-ignored.
- Files written by @Tester: `tests/web/test_web_stage31.py`, `tests/unit/test_quota.py`, `tests/unit/test_llm_override_probe.py`, `tests/unit/test_deploy_files.py` (new); `tests/web/conftest.py`, `tests/web/test_web_fix005.py` (changed); `manuals/manual_testing.md` (HITL section); this report; progress line.
