# Ticket: header link to source price list (HITL / QA)

Status: TEST_PASS (fix_006 TestClient, 2026-10-12; HITL step 6 pending, user-run) — `agent_docs/reports/test_fix_006.md` (P1–P4). Was: INSTRUCTIONS_READY (fix_006) — 2026-10-12: only `price_list_url` (Google Sheets) in `config/web.yaml` → header «Прайс»; local xlsx fallback route **dropped** by user 2026-10-12 (Proposal item 2 "Optional fallback" not implemented). (Was DRAFT 2026-10-11.) **Rolled into** `s3_clarify_noscript_and_ui.md` §3 (user ✅ 2026-10-11). Keep this file as the detailed SSOT for the price-list link; schedule/implement with that UI ticket, not as a separate coder pack.
Origin: user request after S3 web chat HITL; reiterated for CR-001 UI deferrals.
Consumer: web chat header (`src/web/templates/base.html` / header actions).

## Why

During manual testing it is useful to open the supplier price list next to the chat and cross-check names, prices, and availability. Today the file lives at `docs/1sm_price.xlsx` (RO for agents; tracked for humans) but the UI has no link.

## Price list URL (user, 2026-10-11)

Google Sheets copy of the price list (use this as the link target):

https://docs.google.com/spreadsheets/d/1h0v1a_UH94fW2rMM3jSgvZ0m-cRvkzXl/edit?usp=drive_link&ouid=100175021468320567916&rtpof=true&sd=true

Put it in `config/web.yaml` as `price_list_url` (not hardcoded in templates). The local `docs/1sm_price.xlsx` stays a fallback for offline work only.

## Proposal

1. In the chat header (near brand / «Очистить диалог»), add a link such as **«Прайс»** / **«Прайс для проверки»**.
2. Link target — `price_list_url` from `config/web.yaml` (the Google Sheets URL above). If the key is empty, hide the link. Optional fallback: `GET /dev/price-list` serving `docs/1sm_price.xlsx` with a download `Content-Disposition`.
3. Open in a new tab (`target="_blank"` + `rel="noopener noreferrer"`) when it is a downloadable/file URL.
4. Optional: show price-list date from taxonomy / import metadata as a tooltip.
5. Update `manuals/manual_testing.md` (one line: open price list from header when verifying cards).

## Constraints

- Do not put the xlsx under public internet deploy without an explicit decision (stage 3.1 / auth). For local `127.0.0.1` MVP a download link is enough.
- Do not change agent, tools, or catalog build.
- Prefer config over hardcoding the filename if more than one price list may appear later.

## Acceptance

- From the chat page header, a tester can open/download the current price list in one click.
- `scripts/dev/check.sh` / `tests/web/` still green; link target exists in the test/dev layout.
