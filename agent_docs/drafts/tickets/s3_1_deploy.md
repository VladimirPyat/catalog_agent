# Ticket / stage stub: S3.1 — deploy hardening

Status: PLANNED in `agent_docs/plans/stage_3_1.md` (2026-10-13; the plan is the SSOT, the sketch below is superseded: in-memory quota of user requests, Caddy). Was: DRAFT (2026-10-11, @Planner) — **after** local S3 UI works. Origin: S3 answer Q12.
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

---

## Addendum — CR-001 deferred security (2026-10-11)

Origin: `agent_docs/reports/code_review_001.md` **IMP-7**, **NICE-4**. Not in fix_005 coder packs.

### IMP-7 — Traces / results tokens are bearer secrets

- `GET /v1/traces/{trace_id}` and `GET /results/{token}` are unauthenticated; knowledge of the id/token is enough.
- Results store currently ignores stored `conversation_id` on read.
- Before exposing beyond loopback: require **cookie/session match** (or other auth) for traces and results; reject cross-conversation reads.
- Document in manuals that `trace_id` and results `token` are **bearer secrets** (do not log in public channels).

### NICE-4 — Cookie hardening beyond localhost

- Set `Secure` on `conversation_id` when serving over HTTPS.
- Consider CSRF protection for form `POST /` when the app is reachable beyond loopback.
- Keep IP daily quota (already in this ticket’s in-scope list).

Local MVP on `127.0.0.1` may ship without these until this ticket is implemented.
