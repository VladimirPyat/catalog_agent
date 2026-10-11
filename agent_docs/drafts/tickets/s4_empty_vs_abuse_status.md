# Ticket: empty / keyboard-mash vs abuse_suspect (separate UX)

Status: DRAFT (2026-10-11) — deferred; product + agent reply UX. Origin: S4 HITL / eval discussion.
Consumer: `pre_agent_gate`, `agent_reply` statuses/templates, S3 web copy, optional rate-limit later.
Run mode: offline unit tests; no new deps for MVP heuristics.

## Why

Today empty / unreadable input and clear hack attempts both need distinct product behaviour:

| Input | Desired status / UX |
|---|---|
| Empty, whitespace only | Soft ignore — no threat copy (cat on keyboard, child mash). Prefer keep `bad_input` or a quieter variant; **do not** warn about blocking. |
| Structural junk (JSON object, long base64) | `abuse_suspect` — warn that repeated attempts may lead to a block. |
| NL prompt-injection (classifier) | `abuse_suspect` — same warning. |

Mixing “empty” with “hacking” in one message confuses honest users and weakens the abuse warning.

## Scope (when picked up)

1. Freeze status table in `agent_reply` + `manuals/agent_scenarios.md`: empty/whitespace vs abuse copy.
2. Templates: abuse keeps block warning; empty/`bad_input` stays polite and short (no ban language).
3. Optional: treat “only punctuation / symbols, no letters or digits” like empty (soft ignore) — small gate rule + tests; must not catch real catalog tokens.
4. Eval rows: empty / symbol-only → soft status; injection → `abuse_suspect`.
5. Out of scope here: IP rate limits / account bans (deploy ticket).

## Acceptance

- Abuse template mentions possible restriction on repeat; empty template does not.
- Offline gate + template tests green.
- Progress note when implemented.
