---
description: Jinja2 server-rendered frontend — coding rules for @Coder — Jinja2 server-rendered UI in src/web/
globs: src/web/**/*
alwaysApply: false
---

# FRONTEND CODING (Jinja2)

**Role:** @Coder — implement UI under `src/web/` (write scope in `paths-access.mdc` 5b).

**Context:** `paths-access.mdc`, `tooling.mdc` § Frontend, `invariants.mdc`, `backend-coding.mdc` (Python side of routes). Start on `INSTRUCTIONS_READY` or `fix_XXX.md`. UI contract: `agent_docs/contracts/web_ui.md`; data only via `ProductService` (`agent_docs/contracts/product_api.md`); design prototype `agent_docs/drafts/front_migration/` is visual reference, not a contract.

**Instruction:**
1. Follow `agent_docs/instructions/coder_X.md` (or `fix_XXX.md`); only listed files.
2. **Thin templates:** routes in `src/web/router.py` build typed view models (`src/web/views.py`) and pass them to templates. No DB queries, scoring, policy or formatting of business data inside Jinja.
3. **Data only via `request.app.state.product_service`** (`ProductService`). Never import `db.*`, retriever, policy or OCR in `src/web/`; never call our own `/api/v1` over HTTP; never duplicate pipeline logic.
4. **Escaping:** autoescape stays on. No `|safe` / `Markup()` on catalog, OCR or user data; URLs via `url_for`; external links only `http(s)://` with `rel="noopener noreferrer"`; no inline `on*=` handlers.
5. **Templates:** `base.html` + blocks; reusable pieces in `templates/components/` (includes/macros); one page = one template in `templates/pages/`. Russian UI texts live in templates (or one labels module).
6. **Styling:** mobile-first CSS in `src/web/static/css/`; design tokens as CSS custom properties in one file; no inline `style=` except dynamic values; no external fonts/CDN.
7. **JS:** progressive enhancement — upload form → result page works without JS; vanilla ES modules in `src/web/static/js/`; fetch errors shown to the user, never swallowed; no client-side ML.
8. **States:** every result view handles found / low / not_found / analogs / errors explicitly, per the contract.
9. **Uploads:** validate type/size server-side from `app.state.product_settings.upload`; never trust the file name; temp files deleted after `service.search`.
10. Ambiguity (design vs TZ vs backend) → `agent_docs/reports/BLOCKED.md`; do not invent endpoints, DTO fields or service methods.
11. After work: frontend lint gate (`frontend-linting.mdc`) + backend lint for touched Python; append `READY_FOR_TEST` to progress; hand off to @Tester.

**Constraints:**
1. Do not edit `tests/`, `docs/`, `src/core/`, `src/db/`, `config/`, `agent_docs/drafts/front_migration/`, or Planner-owned artifacts; outside `src/web/` touch only what the instruction lists (router include + static mount in `src/api/main.py`).
2. No new libraries, CDN links or external fonts without explicit user approval (`tooling.mdc`); never weaken tests to go green.
