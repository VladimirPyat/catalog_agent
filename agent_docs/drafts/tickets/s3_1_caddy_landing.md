# Ticket (future): Caddy landing page for several apps on one server

Status: DRAFT (user idea 2026-10-13, not in stage 3.1 scope)

## Context

The demo server (193.228.139.99) already runs other Docker containers (host ports 8000, 8888). Stage 3.1 puts Caddy in front of the catalog agent on 80/443.

## Idea

Configure our Caddy as the single entry point of the server:

- `/` — a simple static table-of-contents page with links to the three apps;
- each app on its own path prefix or sslip.io subdomain (e.g. `catalog.<ip>.sslip.io`), proxied to its container/port.

## Open points

- Path prefixes vs subdomains (the chat app uses absolute paths `/`, `/results/…`, `/static/…` — a path prefix needs `root_path` support; subdomains need no app changes).
- Where the landing page and the other apps' routes live (this repo's `Caddyfile` vs a separate server-level proxy repo).
- Other apps must join the Caddy Docker network or be reached via `host.docker.internal` / host ports.
