# Ticket: hardening for real deployments (intranet assistant / e-shop widget)

Status: DRAFT (2026-10-12, @Planner) — future; not in stage 3.1 scope. Origin: S3.1 planning, user Q9 (demo is public now; target deployments are an internal tool for managers or a widget on an online shop).

Stage 3.1 ships a **public demo**: IP daily quota, results ownership, prod config flags, no accounts. Before either target deployment, revisit the items below.

## A. Internal network (managers)

- Auth: SSO / reverse-proxy basic auth / IP allowlist of the office network; per-user quota instead of per-IP (NAT makes all managers one IP).
- Trace panel may be useful for managers/support → enable only for an authenticated role.
- Persistent sessions (restart-safe), audit log of who searched what (retention policy).
- Catalog refresh pipeline from the live price list (today: CSV in git, DB built in the image).

## B. Public e-shop site

- Integration surface: JSON API (or embeddable widget) instead of the demo HTML; CORS allowlist of the shop domain; API key or signed token between shop backend and the agent; `X-Conversation-Id` only from the trusted backend.
- Abuse: CAPTCHA / proof-of-work after N requests, global daily LLM budget cap, provider-side spend limit, bot detection; quota store shared across workers (Redis/SQLite) if more than one worker.
- Security headers via proxy (CSP, HSTS, frame-ancestors for the widget), CSRF tokens if cookies are used cross-site.
- Privacy (EU server): privacy notice, IP hash retention, trace retention and cleanup script (deferred in S3.1), no personal data in traces.
- Reliability: several workers → external session store; monitoring/alerting on `/health` and error rate.

## Dependency

Stage 3.1 TEST_PASS; product decision on which target comes first.
