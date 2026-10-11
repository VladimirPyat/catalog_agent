# Ticket / stage stub: S3.1 — deploy hardening

Status: DRAFT (2026-10-11, @Planner) — **after** local S3 UI works. Origin: S3 answer Q12.
Not a masterplan stage row yet — @Architect may promote to roadmap when the user is ready.

## Goal

Run the same FastAPI app on a remote host (European server target from D-029) with minimal abuse controls. Local S3 stays `127.0.0.1` without auth.

## In scope (when launched)

- Bind / reverse-proxy notes (e.g. uvicorn behind nginx/caddy); TLS terminates at proxy.
- **IP daily quota** for chat turns — proposed default **20 requests / IP / day** (configurable). Implementation sketch (pick at planning time):
  - in-process counter + optional SQLite table; or
  - proxy rate-limit (`limit_req`) for a first cut.
- Clear 429 response (Russian message) when quota exceeded.
- Document env/config keys in `manuals/configuration_guide.md` + deploy section in `quickstart.md` or a short `manuals/deploy.md` if needed.
- No full auth/accounts in this stub unless the user expands scope.

## Out of scope

- Telegram bot.
- Postgres migration.
- Changing agent behaviour.
- Playwright.

## Dependency

S3 TEST_PASS (chat page + ChatService stable). Prefer completing `s3_app_logging.md` first so production has file logs.

## Note for @Architect

If this becomes a formal stage, add a masterplan row (e.g. S3.1) and open points; until then this ticket is the SSOT.
