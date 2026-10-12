# Ticket: S3 — noscript clarify fallback + UI polish verify

Status: TEST_PASS (fix_006 TestClient, 2026-10-12; HITL pending, user-run) — `agent_docs/reports/test_fix_006.md` (IMP-8 noscript POST + JS compose green; pack verdict FAIL only on DEF-006-1 in `s3_ui_current_filters`). Was: INSTRUCTIONS_READY (fix_006) — 2026-10-12, `agent_docs/instructions/fix_006.md` + `tester_fix_006.md`; scope-2 spot-check moved to the final gate after fix_005 Pack C; §3 = Google Sheets link only (no `GET /dev/price-list`, user 2026-10-12). (Was DRAFT 2026-10-11, @Planner.) Origin: CR-001 **IMP-8** (+ related UI verification).
Not in `fix_005` coder packs — user deferred.

## Goal

Restore a usable clarify-facet path when JavaScript is disabled, and verify stage-3 UI polish items that were believed working at review time.

## Context

BUG-004 switched clarify facets to `type="button"` + compose-into-textarea (`clarify_compose.js`). With JS off, `<noscript>` warns buttons are inert; free-text Submit still works. Stage 3 plan / coder_3 originally required chat to work with JS disabled, including facet → form POST as plain `text`.

## In scope

1. **IMP-8 — noscript facet POST fallback**
   - When JS is unavailable: provide `<noscript>` (or progressive) forms that POST `text="{label}: {value}"` per facet value (original S3 behaviour).
   - Keep compose-into-textarea UX when JS is present (BUG-004).
   - Do not reintroduce single-value-only agent API; text path only (D-028).

2. **UI polish verification (HITL / TestClient as appropriate)**
   - Confirm clarify buttons / compose flow still match `manuals/manual_testing.md`.
   - Spot-check status line, applied chips, card cap, results table link after fix_005 lands (no duplicate soft-fallback regressions).
   - User note (2026-10-11): facet buttons were believed to work in practice — **verify** here rather than patching blindly in fix_005.

3. **Header link to source price list (HITL / QA)** — detail also in `s3_header_price_list_link.md`
   - Purpose: during manual testing, open the supplier price list next to the chat and check that agent cards/ids match real rows (names, prices, availability) — not invented SKUs.
   - In the chat header (near brand / «Очистить диалог»), add a link e.g. **«Прайс»** / **«Прайс для проверки»**.
   - Link target: `price_list_url` in `config/web.yaml` = Google Sheets copy https://docs.google.com/spreadsheets/d/1h0v1a_UH94fW2rMM3jSgvZ0m-cRvkzXl/edit?usp=drive_link&ouid=100175021468320567916&rtpof=true&sd=true (user, 2026-10-11). Empty key → no link. Optional offline fallback: `GET /dev/price-list` → `docs/1sm_price.xlsx`.
   - `target="_blank"` + `rel="noopener noreferrer"` when opening a file/URL.
   - Do **not** expose the xlsx on a public deploy without an explicit decision (see `s3_1_deploy.md` / auth). Local `127.0.0.1` download link is enough for MVP.
   - One line in `manuals/manual_testing.md`: open price list from header when verifying cards vs catalog.

## Out of scope

- Agent / LLM / prompt changes.
- Deploy auth / CSRF (`s3_1_deploy.md`).
- Playwright unless later approved.
- Shipping the price-list download on a non-localhost public host (deploy ticket).

## Dependency

User decision 2026-10-12: implement **before** CR-001 `fix_005` (no functional dependency). Bundled with `s3_ui_current_filters.md` into one UI pack. The scope-2 spot-check of results table / card cap / enrich moves to the final regression after `fix_005` Pack C.

## Acceptance (when scheduled)

- [ ] With JS disabled, a facet control can submit a turn (POST `text=…`) and produce a clarify/results reply.
- [ ] With JS enabled, compose-into-textarea + single Submit still works (multi-append).
- [ ] Header has a one-click price-list open/download for local/dev; tester can cross-check agent products against the file.
- [ ] Manual checklist updated (noscript path + «Прайс» for card verification); Tester report notes both.
