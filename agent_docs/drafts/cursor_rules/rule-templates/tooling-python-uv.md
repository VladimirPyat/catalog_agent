---
description: Tooling SSOT for Python + uv projects (examples: FastAPI/Jinja2, Docker/Postgres) — source for tooling.mdc
alwaysApply: true
---

# PROJECT TOOLING (SSOT)

<!-- TEMPLATE for /arch-bootstrap step `tooling`. Project-specific rows (marked «example») come from an
earlier project: replace them from the masterplan or drop them. Keep the policy rows. -->

**Role:** All agents when installing packages, downloading models/assets, or running lint/test/dev commands.

**Context:** Drafted by @Architect (`/arch-bootstrap` step `tooling`) for the masterplan stack; @Planner may add rows for a stage after user ✅. Policy → `invariants.mdc` § EXTERNAL ACQUISITION; how to run commands → `command-execution.mdc`.

**Instruction:**
1. Do not change lockfiles, install packages, download models/weights, or pull large assets unless the approved plan/instructions say so **or** the user explicitly approves.
2. When approved, use **only** the commands in the tables below (or a command the user/Planner spelled out).
3. If a missing dependency/model blocks progress → notify the user / `BLOCKED.md`; do not improvise alternate managers or silent downloads.
4. Prefer `scripts/dev/*` wrappers over raw commands: they source `env.sh` and are safe to auto-run (no DB writes, downloads, or deletes).

## Python

| Setting | Value |
|---|---|
| Manager | `uv` |
| Manifest | `pyproject.toml` + `uv.lock` (tracked) |
| Add dependency (needs approval) | `uv add <package>` / `uv add --dev <package>` / `uv add --optional <group> <package>` |
| Run tool/script | `uv run --locked <cmd>` |
| Forbidden | `pip install`, `poetry add`, bare `python -m pip`, `uv pip install`, `uv lock --upgrade` without approval |

| Purpose | Command |
|---|---|
| Project env (once per shell) | `source scripts/dev/env.sh` — `TMPDIR` and tool caches under `.cache/` |
| Sync deps | `uv sync --locked` (never re-locks; fails if `uv.lock` is stale → ask the user) |
| Sync + optional groups | `uv sync --locked --extra <group>` |
| Tests | `scripts/dev/test.sh` or `uv run --locked pytest tests/ -q` |
| Lint | `scripts/dev/lint.sh` or `uv run --locked ruff check src/` |
| Type check | `uv run --locked mypy src/` |
| Security | `uv run --locked bandit -r src/ -ll` |
| All gates | `scripts/dev/check.sh` |
| App (example) | `uv run --locked uvicorn api.main:app --app-dir src --host 127.0.0.1 --port 8080` |
| Migrations (example) | `uv run --locked alembic upgrade head` (downgrade → ask the user) |

`pyproject.toml` keeps caches inside the project: `[tool.pytest.ini_options] cache_dir = ".cache/pytest"`, `[tool.ruff] cache-dir = ".cache/ruff"`, `[tool.mypy] cache_dir = ".cache/mypy"`.

## Frontend (example: Jinja2, server-rendered)

| Setting | Value |
|---|---|
| Stack | FastAPI `Jinja2Templates` + `StaticFiles`; plain CSS + vanilla JS |
| Location | per `paths-access.mdc` `Project folders` |
| Build step | none — no Node/npm/bundler |
| Needs explicit user ✅ | any JS/CSS framework, CDN links, external web fonts, `playwright` |

## Docker / Postgres (example)

| Purpose | Command |
|---|---|
| Start DB | `docker compose up -d` |
| Status / logs | `docker compose ps` / `docker compose logs <service>` |
| Stop DB | `docker compose down` (never `-v` without the user) |

Containers usually need Run Mode «Auto-review» (see `planner-instructions.mdc`). `DATABASE_URL` → `.env.example`.

**Constraints:**
1. Switching stacks = edit the tables above only; do not scatter alternate commands in domain rules.
