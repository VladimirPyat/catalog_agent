# Ticket: tools — capacity 1000 ≈ 1024 (TB / GB tolerance)

Status: DONE (2026-10-11) — table in `src/catalog/equivalents.py` (storage.capacity only; RAM has no decimal sizes), used by validator + query for `$eq` / `$in`; `applied` as sent; integration tests on the real-CSV DB. Origin: S4 eval e029 («SSD Kingston на 1 ТБ»).
Consumer: `src/catalog/` (filter validator / executor), contract `tools_api`.
Run mode: offline unit + integration on the real DB.

## Why

Users say «1 ТБ»; vendors write 1000 GB or 1024 GB (e.g. Kingston `SKC600/1024G` is stored as 1000). S0 extraction maps `1Tb → 1000`, so the catalog is consistent, but the agent or the user may send 1024 (or 512 vs 500, 2048 vs 2000). This should be handled by the tools, not the agent prompt.

## Scope

1. In the validator or executor, for storage `capacity` (and RAM capacity if needed): treat binary and decimal sizes as the same value — `$eq: 1000` and `$eq: 1024` both match rows stored as 1000 or 1024; same for 2000/2048, 500/512, 250/256, 4000/4096.
2. Keep `applied` as the agent sent it; the tolerance is applied when building the query.
3. Document the rule in `agent_docs/contracts/tools_api.md` and `manuals/architecture.md`.

## Out of scope

- Prompt changes; eval gold already uses `$eq: 1000` for e029.

## Acceptance

- Unit: `capacity $eq 1024` returns the same ids as `$eq 1000` for storage.
- Eval e029 still passes; no change in other storage cases.
