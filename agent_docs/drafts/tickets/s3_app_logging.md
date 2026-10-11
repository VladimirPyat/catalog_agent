# Ticket: application logging (levels + optional file)

Status: DRAFT (2026-10-11, @Planner) — not part of S3 Phase B gate. Origin: S3 answer Q6.
Run mode: sandbox; no new dependencies expected (stdlib `logging`).

## Current fact (2026-10-11)

There is **no** project-wide logger setup in runtime code:

- `src/core/settings.py` only exposes `DATABASE_URL`.
- Modules use bare `logging.getLogger(__name__)` (`src/agent/orchestrator.py`, `src/llm/client.py`, `src/llm/structured.py`, live tests).
- No `basicConfig`, `dictConfig`, or `FileHandler` for the app.
- Alembic has its own `fileConfig` in `alembic/env.py` (migrations only).

JSONL turn traces (`data/traces/`) already exist and are separate from text logs.

## Proposal

1. Add a small init in `src/core/logging_setup.py` (name flexible): configure root/app loggers from `config/logging.yaml` or env (`LOG_LEVEL`, optional `LOG_FILE`).
2. Default: stderr, level INFO; optional append file under `data/logs/app.log` (gitignored — add row via `paths-access` draft + `.gitignore` when implementing).
3. Call once from FastAPI lifespan (`api.main`) and document for `scripts/dev/run.sh` / uvicorn.
4. Never log API keys, full `.env`, or provider secrets (invariants).
5. Update `manuals/configuration_guide.md`.

## Out of scope

- Changing JSONL trace format.
- Centralized log shipping / ELK.
- Deploy bind / rate limits (see `s3_1_deploy.md`).

## Acceptance

- With file enabled, a chat turn produces at least one INFO/ERROR line on disk without secrets.
- `scripts/dev/check.sh` green; offline tests may assert logger configuration helper only.
