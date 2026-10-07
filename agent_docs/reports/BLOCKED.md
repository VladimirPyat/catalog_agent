# BLOCKED

## 2026-10-07 — `uv add xlrd` cannot run from the agent host

- User approved installing `xlrd` (for `.xls` price lists). Command: `uv add xlrd` (sandbox, then retried with `full_network`).
- Result: sandbox → `pypi.org` request failed (proxy tunnel reset); with `full_network` → DNS lookup of `pypi.org` failed (`Name or service not known`). `pyproject.toml` / `uv.lock` unchanged.
- Impact: none until stage S1 (the 2018 `.xls` is a structure example only; the primary list `docs/1sm_price.xlsx` is `.xlsx`).
- Needed from the user: run `uv add xlrd` in a terminal with internet access (or allow the agent host to reach PyPI), then tell the Architect/Planner. Same applies to every dependency in masterplan section 8 and to live LLM calls.

### Resolution — 2026-10-07 (appended by @Architect, history above kept)

- RESOLVED. The parent installed the dependency batch (xlrd, openpyxl, sqlalchemy, alembic, pydantic-settings, pyyaml, jinja2, uvicorn, httpx, openai; dev: ruff, mypy, bandit, types-pyyaml) in one `uv add` with the sandbox disabled (permission `all`) after user approval. `full_network` alone failed on DNS, so installs require `all`. See `pyproject.toml` / `uv.lock` and masterplan v2.1 section 8.
