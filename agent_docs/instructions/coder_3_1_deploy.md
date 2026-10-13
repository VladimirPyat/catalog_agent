# Coder instructions — stage 3.1, deploy files + manuals (Docker, Caddy, GitHub Actions)

Status: **READY** (2026-10-13, @Planner; user ✅ 2026-10-13). Run **after** `coder_3_1.md` (needs `config/web.prod.yaml`, `llm.probe`, the new env keys). Plan: `agent_docs/plans/stage_3_1.md` § 2.1, 2.9. Contracts: `chat_api.md` § Stage 3.1, `llm_engine.md` § Provider override and probe. Tests/review: `tester_3_1.md`.
Run mode: sandbox. **No `docker build` / `docker compose up` / network** here — the image is built on the server by the user. Allowed static checks only (below). No new Python deps.

## Approved new paths (user ✅ 2026-10-12/13)

| Path | Purpose | Owner | Git |
|---|---|---|---|
| `Dockerfile`, `compose.yaml`, `Caddyfile`, `.dockerignore` (root) | image build, services, reverse proxy | @Coder | tracked |
| `scripts/deploy/` | container entrypoint (`entrypoint.sh`) | @Coder | tracked |
| `.github/workflows/` | GitHub Actions: `deploy.yml` (manual «Deploy») | @Coder | tracked |

No new ignored folders (traces and Caddy data live in **named Docker volumes**). Add these three rows to «Структура проекта» in `manuals/architecture.md`.

## Pack D — infra files (commit 4)

1. **`Dockerfile`** (two stages, same base image so the venv paths match):
   - `ARG PYTHON_IMAGE=python:3.12-slim` (pin a patch tag, e.g. `python:3.12.x-slim` — take the version from `uv run --locked python --version`); `uv` binary copied from `ghcr.io/astral-sh/uv:<pinned version>` (`COPY --from=… /uv /uvx /bin/`; use the local `uv --version`).
   - **builder**: `WORKDIR /app`; `ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv`; copy `pyproject.toml uv.lock` → `uv sync --locked --no-dev`; copy `src/ dev/ config/ alembic/ alembic.ini data/catalog_ready/`; `ENV PYTHONPATH=src:. DATABASE_URL=sqlite:///data/db/catalog.db`; `RUN mkdir -p data/db && .venv/bin/alembic upgrade head && .venv/bin/python -m dev.catalog_build import` (exact flags per `dev/catalog_build/__main__.py`; fail the build on non-zero).
   - **runtime**: fresh base; non-root user `app` (fixed uid 10001); `WORKDIR /app`; copy from builder `/app/.venv`, `/app/data/db/catalog.db`; copy from context `src/ config/ alembic/ alembic.ini scripts/deploy/`; `mkdir -p data/traces && chown -R app:app data`; `ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=src PYTHONUNBUFFERED=1 DATABASE_URL=sqlite:///data/db/catalog.db WEB_CONFIG_PATH=config/web.prod.yaml`; `USER app`; `EXPOSE 8080`; `HEALTHCHECK` with `python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=3)"`; `ENTRYPOINT ["/app/scripts/deploy/entrypoint.sh"]`. No `dev/`, `tests/`, `docs/`, `agent_docs/`, `.env` in the runtime stage.
2. **`scripts/deploy/entrypoint.sh`** (`#!/usr/bin/env bash`, `set -euo pipefail`, executable bit in git): if `${LLM_PREFER_PROVIDER:-}` non-empty → `if python -m llm.probe "$LLM_PREFER_PROVIDER"; then export LLM_PROVIDER="$LLM_PREFER_PROVIDER"; echo "entrypoint: using provider $LLM_PREFER_PROVIDER" >&2; else echo "entrypoint: provider $LLM_PREFER_PROVIDER unavailable, staying on config default" >&2; fi` (probe failure must not stop the start). Then `exec uvicorn api.main:app --app-dir src --host 0.0.0.0 --port 8080 --workers 1 --proxy-headers --forwarded-allow-ips="*"`. Comment (one line): `*` is safe only because the app port is not published — only Caddy can reach it.
3. **`compose.yaml`** (Compose v2, no `version:` key):
   - `app`: `build: .`; `env_file: .env`; `environment: WEB_CONFIG_PATH: config/web.prod.yaml`, `LLM_PREFER_PROVIDER: ${LLM_PREFER_PROVIDER-openai}` (no colon on purpose: unset → `openai`, explicit empty in `.env` → probe skipped; one-line comment); `volumes: [traces:/app/data/traces]`; `expose: ["8080"]` (no `ports:`); `restart: unless-stopped`; `logging: driver json-file, options max-size 10m, max-file 5`.
   - `caddy`: `image: caddy:<pinned 2.x tag>`; `ports: ["${HTTP_PORT:-80}:80", "${HTTPS_PORT:-443}:443"]` (host ports overridable from the server `.env` if 80/443 are taken; HTTPS via sslip.io needs the defaults); `environment: SITE_ADDRESS: ${SITE_ADDRESS:-:80}`; volumes `./Caddyfile:/etc/caddy/Caddyfile:ro`, `caddy_data:/data`, `caddy_config:/config`; `depends_on: app` (condition `service_healthy`); `restart: unless-stopped`; same log rotation.
   - `volumes: traces, caddy_data, caddy_config`.
4. **`Caddyfile`**: `{$SITE_ADDRESS::80} { encode gzip; reverse_proxy app:8080; header { X-Content-Type-Options nosniff; X-Frame-Options DENY; Referrer-Policy same-origin; -Server } }`. Comment: `SITE_ADDRESS` in the server `.env`: empty → plain HTTP on :80; `<ip-with-dashes>.sslip.io` → automatic HTTPS (then `cookie_secure: true` in `config/web.prod.yaml` via git). HSTS: not now (add after HTTPS works — note in `manuals/deploy.md`).
5. **`.dockerignore`** — rewrite (drop the Gradle/Node leftovers): `.git`, `.github`, `.venv`, `.cache`, `.trash`, `.cursor`, `.pytest_cache`, `**/__pycache__`, `*.pyc`, `.env`, `.env.*`, `docs/`, `agent_docs/`, `manuals/`, `tests/`, `dev/colab_eval/`, `data/db/`, `data/taxonomy/`, `data/traces/`, `data/tmp/`, `data/eval/`, `data/catalog_ready/reports/`, `*.log`, `*.db`, `*.sqlite*`, IDE files. Must **keep**: `src/`, `dev/` (builder only), `config/`, `alembic/`, `alembic.ini`, `data/catalog_ready/*.csv`, `scripts/deploy/`, `pyproject.toml`, `uv.lock`, `Caddyfile` (mounted, not copied — harmless).
6. **`.github/workflows/deploy.yml`**: `name: Deploy`; `on: workflow_dispatch`; `permissions: contents: read`; `concurrency: {group: deploy, cancel-in-progress: false}`; one job `runs-on: ubuntu-latest`, `timeout-minutes: 30`, no third-party actions:
   - step «SSH key»: write `secrets.DEPLOY_SSH_KEY` to `~/.ssh/id_deploy` (chmod 600), `secrets.DEPLOY_KNOWN_HOSTS` to `~/.ssh/known_hosts`.
   - step «Deploy»: `ssh -i ~/.ssh/id_deploy -o BatchMode=yes "${{ secrets.DEPLOY_USER }}@${{ secrets.DEPLOY_HOST }}" "set -e; cd '${{ secrets.DEPLOY_PATH }}'; git pull --ff-only; docker compose up -d --build; for i in \$(seq 1 30); do docker compose exec -T app python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=3)\" && exit 0; sleep 3; done; docker compose logs --tail=80 app; exit 1"` (pass secrets via `env:` + `"$VAR"` rather than inline `${{ }}` inside the script body where possible).
   - Secrets list in a header comment: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`, `DEPLOY_PATH`. No API keys in Actions.
7. **`.env.example`** — ALREADY DONE by the parent agent on 2026-10-13 (user request); do not edit. Actual block: `SITE_ADDRESS=` plus commented optional `QUOTA_IP_SALT`, `LLM_PREFER_PROVIDER=openai`, `WEB_CONFIG_PATH` (salt auto-generated, provider default in `compose.yaml`). The draft below is superseded:
   ```
   # --- Deploy (stage 3.1; server .env, read by docker compose) ---
   # Salt for hashing client IPs in the daily request quota (required when the quota is on).
   # Generate once: python -c "import secrets; print(secrets.token_hex(32))"
   QUOTA_IP_SALT=
   # Provider to try at container start (name from config/llm/providers.yaml); empty = keep the config default (qwen).
   LLM_PREFER_PROVIDER=
   # Chat config file; compose already sets config/web.prod.yaml for the container.
   # WEB_CONFIG_PATH=config/web.prod.yaml
   # Caddy site address: empty = HTTP on :80; later e.g. 203-0-113-10.sslip.io for HTTPS.
   SITE_ADDRESS=
   ```
   Also fix the `LOG_LEVEL` comment: «in Docker it is read from `.env` via `env_file`; for `scripts/dev/run.sh` export it».

## Pack E — manuals (commit 5, Russian)

1. **`manuals/deploy.md`** (NEW, Russian, for the user; written from the files above):
   1. Что получится: схема Caddy → app, один процесс, что сбрасывается при рестарте (сессии, таблицы результатов, счётчики лимита).
   2. Требования к серверу: Docker; проверка `docker compose version`; если нет — установка плагина compose из официального репозитория Docker для дистрибутива сервера (`apt-get install docker-compose-plugin` для Debian/Ubuntu с репозиторием Docker; ссылка на docs.docker.com); файрвол — открыты 22, 80, 443.
   3. GitHub (действия пользователя): создать репозиторий, `git remote add origin …`, `git push`; на сервере — read-only deploy key (`ssh-keygen -t ed25519`, публичный ключ в Settings → Deploy keys), `git clone` в каталог `DEPLOY_PATH`.
   4. `.env` на сервере: пользователь готовит `.env` локально (по образцу `.env.example`: обязательны только ключи провайдеров — `QWEN_API_KEY` и `OPENAI_API_KEY`; `SITE_ADDRESS` пока пустой. Соль генерируется приложением сама при старте; провайдер: контейнер всегда сначала проверяет openai и остаётся на qwen, если openai недоступен — `LLM_PREFER_PROVIDER` в `.env` нужен только чтобы попробовать другого провайдера или отключить проверку пустым значением) и копирует его по SSH в корень клона на сервере, рядом с `compose.yaml`: `scp .env <user>@<host>:<DEPLOY_PATH>/.env`, затем на сервере `chmod 600 .env`. Объяснить: compose читает этот файл через `env_file: .env` и передаёт значения в контейнер как переменные окружения; в образ `.env` не попадает (`.dockerignore`), в git тоже (`.gitignore`), поэтому `git pull` и кнопка Deploy его не трогают. После правки `.env` — `docker compose up -d` (пересоздаёт контейнер с новыми переменными; `restart` их не перечитывает).
   5. Первый запуск по HTTP: `docker compose up -d --build`, `docker compose ps`, `docker compose logs -f app` (строка `entrypoint: using provider …` / `staying on config default`, `chat app ready`), открыть `http://<ip>/`, счётчик в шапке.
   6. Обновление вручную (`git pull --ff-only && docker compose up -d --build`) и кнопкой: секреты репозитория (`DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` — отдельный ключ для входа Actions на сервер, его публичная часть в `~/.ssh/authorized_keys` пользователя деплоя; `DEPLOY_KNOWN_HOSTS` — вывод `ssh-keyscan <host>`; `DEPLOY_PATH`), Actions → Deploy → Run workflow, как читать лог.
   7. HTTPS через sslip.io (позже): `SITE_ADDRESS=<ip-через-дефисы>.sslip.io` в `.env`, `cookie_secure: true` в `config/web.prod.yaml` через git, `docker compose up -d`; проверка сертификата; затем по желанию HSTS.
   8. Настройки прода: `config/web.prod.yaml` (лимит, счётчик, панель трассировки, JSON API, `/docs`) — меняются только через git; смена модели: `default_model` в `config/llm/providers.yaml` через git, провайдер по умолчанию — openai с откатом на qwen (задан в `compose.yaml`); другой — `LLM_PREFER_PROVIDER` в `.env` + `docker compose up -d`.
   9. Трейсы и логи: `docker compose logs app`; трейсы в томе `traces` (`docker compose cp app:/app/data/traces ./traces_copy`); очистка — позже (скрипт не входит в этап).
   10. Частые проблемы: нет `QWEN_API_KEY` → контейнер не стартует; нет `OPENAI_API_KEY` → в логе «provider openai unavailable, staying on config default», работаем на qwen; `git pull` не fast-forward → на сервере правили отслеживаемые файлы.
2. `manuals/quickstart.md`: section «Развёртывание на сервере» — 3–5 lines + link to `deploy.md`.
3. `manuals/index.md`: row `deploy.md` — «Развёртывание на сервере: Docker, Caddy, кнопка Deploy». `README.md`: link «Развёртывание» next to the other manuals.
4. `manuals/architecture.md`: «Структура проекта» — rows for `Dockerfile` / `compose.yaml` / `Caddyfile`, `scripts/deploy/`, `.github/workflows/`; one paragraph «Развёртывание» (image stages, DB built from CSV at build time, one worker, Caddy in front).

## Verification (record commands + exit codes in progress)

```bash
source scripts/dev/env.sh
bash -n scripts/deploy/entrypoint.sh
test -x scripts/deploy/entrypoint.sh && echo "exec bit ok"   # git mode 100755 is set when the user commits
uv run --locked python -c "import yaml,sys; [yaml.safe_load(open(p)) for p in ('compose.yaml','.github/workflows/deploy.yml','config/web.prod.yaml')]; print('yaml ok')"
uv run --locked python -c "import sys; sys.path.insert(0,'src'); from api.web_config import load_web_config; print(load_web_config('config/web.prod.yaml'))"
rg -n "OPENAI_API_KEY|QWEN_API_KEY|sk-" Dockerfile compose.yaml Caddyfile .github/ scripts/deploy/   # → no values (names in docs only)
scripts/dev/check.sh
```

Do **not** run `docker compose …` from the agent: `env_file: .env` makes Compose read the local secrets file, and commands like `docker compose config` print the values into agent output/logs. The user may run Compose himself (locally or on the server). Mark Docker checks «not run» — the user verifies on the server (`manual_testing.md` § Деплой).

## Commits (only when the user asks)

4. `stage 3.1 D: Dockerfile, compose, Caddy, entrypoint, deploy workflow, .env.example`
5. `stage 3.1 E: deploy manual and docs`

## Handoff

Append `stage 3.1 deploy READY_FOR_TEST` (files, commands + exit codes, what was not runnable) to `agent_docs/progress/stage_3_1.md` → @Tester per `tester_3_1.md`.
