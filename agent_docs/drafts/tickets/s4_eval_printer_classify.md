# Ticket: classifier — peripherals → `category_unsupported` (printer case)

Status: DONE (2026-10-12) — prompt few-shots applied; eval row e049 added; e049 not among failures in EVAL_CONTROL_RUN2 (qwen-flash/dual). Origin: HITL S3 (item 10).
Consumer: S4 eval dataset + `classify_v1` / `single_v1`. **D-028:** prompt change → new snapshot + re-baseline.

### Done
- Tightened `classify_v1.md`: peripherals → `category_unsupported` (not `out_of_scope`); few-shots for printer / monitor / PSU.
- Mirrored rule in `single_v1.md` few-shot line.

### Still TODO (remember before freeze)
1. **Eval row:** «принтер лазерный для дома» → `category_unsupported` (not `out_of_scope`) in draft + work + review CSV.
2. Live smoke on qwen after user finishes dataset review.

Run mode: offline FakeLLM unit where possible; live classify smoke optional; eval case in dataset when S4 harness ready.

## Why

Query: «принтер лазерный для дома» returned **`out_of_scope`**.  
Per `classify_v1.md`, hardware/peripherals **not in the category list** should be **`category_unsupported`** (examples already mention monitors if absent). Printers are in-scope as “PC-related shopping” but **unsupported** by the MVP catalog (gpu/cpu/motherboard/ram/storage only) — not poems/chat/`out_of_scope`.

## Scope

1. Add few-shot (and tighten wording if needed) in `src/llm/prompts/classify_v1.md` (+ `single_v1.md` if it duplicates classify rules):
   - «принтер лазерный для дома» → `category_unsupported`;
   - optional: monitor/keyboard similar.
2. Add an eval / scenario row (dataset draft or `manuals/agent_scenarios.md` + S4 case when dataset freeze allows) expecting `category_unsupported`, not `out_of_scope`.
3. Live smoke (qwen): same query → `category_unsupported` after prompt change.
4. Document D-028 snapshot bump for S4.

## Out of scope

- Adding a `printer` category or scraping printers into the DB.
- Web UI copy (already has a note for `category_unsupported`).
- BUG-003 frontend work.

## Acceptance

- Prompt examples committed; offline/live check shows disposition `category_unsupported` for the printer query (model-dependent — record provider).
- Eval case listed for S4 gate; mutation/oracle N/A (non-search turn).
- No unrelated tool/executor changes.
### Done (dataset)
- Eval row `e049`: printer → category_unsupported in draft/work/review.
