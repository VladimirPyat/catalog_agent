# Rule templates

Examples for `/arch-bootstrap`. Cursor does not load anything from this folder as a rule (only `.cursor/rules/` is loaded), and files here use `.md`, not `.mdc`, so no glob can activate them by accident.

Templates are **examples, not rules**: they come from earlier projects and contain their paths, product names, and contracts. `/arch-bootstrap` copies the structure and the reusable instructions and replaces every project-specific fact from the current masterplan.

Maintained by the human. Agents read only.

## Adding a template

Copy a good rule from any project here as `.md` (any subfolder), strip nothing. @Architect finds templates by listing this folder and reading the front matter `description` — make it say which stack it is for (e.g. "React + Vite frontend coding: …"). A catalog row below is nice to have, not required.

Saved a `.mdc` by habit? Rename it to `.md` — `.mdc` files here risk being treated as live rules.

## Catalog

| Template | Use when the masterplan has | Typical project rule |
|---|---|---|
| `_skeleton.md` | a component the user chose to draft without a template | any new domain rule |
| `tooling-python-uv.md` | Python + uv (+ Docker / Postgres, Jinja2 as examples) | `tooling.mdc` |
| `backend-python/backend-coding.md` | Python backend / pipeline code | `backend-coding.mdc` |
| `backend-python/backend-linting.md` | ruff / mypy / bandit gate | `backend-linting.mdc` |
| `backend-python/backend-testing.md` | pytest | `backend-testing.mdc` |
| `frontend-react/frontend-coding.md` | React + TypeScript SPA under `frontend/` | `frontend-coding.mdc` |
| `frontend-react/frontend-linting.md` | frontend lint gate | `frontend-linting.mdc` |
| `frontend-react/frontend-testing.md` | frontend unit / E2E tests | `frontend-testing.mdc` |
| `frontend-jinja2/frontend-coding.md` | server-rendered UI (FastAPI + Jinja2) | `frontend-coding.mdc` |
| `frontend-jinja2/frontend-linting.md` | Jinja2 UI lint gate | `frontend-linting.mdc` |
| `frontend-jinja2/frontend-testing.md` | Jinja2 UI tests with TestClient | `frontend-testing.mdc` |
| `llm-wrapper-design.md` | LLM / VL / OCR / tool-calling components (planner-side design) | `llm-wrapper-design.mdc` |
| `pptx-presentation.md` | a presentation track | `pptx-presentation.mdc` |

Pick one frontend family per project (`frontend-react/` or `frontend-jinja2/`); both derive the same rule names.

`tooling-python-uv.md` is a cleaned-up version (policy rows + `uv --locked`, `scripts/dev` wrappers, examples marked); the project's `.cursor/rules/tooling.mdc` stays active until `/arch-bootstrap` drafts the new one.
