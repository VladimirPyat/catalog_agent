# Ticket: header link to source price list (HITL / QA)

Status: DRAFT (2026-10-11) — future UI nicety; not part of BUG-003/004 gate.
Origin: user request after S3 web chat HITL.
Consumer: web chat header (`src/web/templates/base.html` / header actions).

## Why

During manual testing it is useful to open the supplier price list next to the chat and cross-check names, prices, and availability. Today the file lives at `docs/1sm_price.xlsx` (RO for agents; tracked for humans) but the UI has no link.

## Proposal

1. In the chat header (near brand / «Очистить диалог»), add a link such as **«Прайс»** / **«Прайс для проверки»**.
2. Serve the file safely for local/dev use, e.g.:
   - `StaticFiles` mount or a dedicated `GET /dev/price-list` that returns `docs/1sm_price.xlsx` with a download `Content-Disposition`, **or**
   - document that the link points at a configured path / URL from `config/web.yaml` (`price_list_url` or `price_list_path`).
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
