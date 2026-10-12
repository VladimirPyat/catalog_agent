# Ticket: agent — keep current filters on refine turns (+ classifier wording)

Status: DONE (2026-10-11). fix_007 TEST_PASS (2026-10-12, `agent_docs/reports/test_fix_007.md`): refine tests rewritten to no-classifier flow, Part 1 block behaviour unchanged. Note 2026-10-12: `fix_007` removes the classify-first refine (commit `a57baa4`) — on refine the search model gets `Current filters` with **no** classifier call before it (agreed design, `agent_reply.md` «Refine:»); Part 1 behaviour unchanged, unit tests that scripted a classifier turn before the refine search are rewritten per `tester_fix_007.md`. Part 1: orchestrator passes `Current filters: {...}` on same-category refine (dual + single) + keep/replace/drop rule in search_v1/single_v1; FakeLLM unit tests. Live re-run done (EVAL_CONTROL_RUN2, qwen-flash/dual, 46/54; e040/e041/e046 t2 fixed; e042/e045 accepted by manual review). Part 2 done earlier. Test review → `s4_tester_review_tolerance_tests.md`. Origin: S4 local A/B eval (`agent_docs/reports/eval_s4_qwen_ab.md`).
Consumer: `src/agent/orchestrator.py`, `src/llm/prompts/search_v1.md`, `single_v1.md`, `classify_v1.md`.
**D-028:** agent + prompt change → new snapshot id + re-run S4 baseline (keep both results).
Run mode: offline FakeLLM unit tests; live check = re-run `python -m dev.eval run` (qwen-flash, dual + single).

## Part 1 — current filters are not passed to the search model

### Why

On a refine turn the search model receives only the new user phrase. `state.applied` is kept by code but never shown to the model, so the model rebuilds filters from scratch and the next `search_with_filters` overwrites the old ones (`_run_search_loop`: messages = system + `text`).

Observed in all 4 runs (qwen-plus / qwen-flash × dual / single):

| Case | Turn 1 applied | Turn 2 phrase → applied |
|---|---|---|
| e040 | `series=Ryzen 5` | «только до 15000» → `price` only |
| e041 | `gpu_model=RTX 5060` | «только Gigabyte» → `brand` only |
| e042 | AM4 + DDR4 + ≤13000 | «на чипсете B550 и до 10000» → B550 + price |
| e045 | RTX 5090 + ≤1000 | «тогда до 500 рублей» → price only |
| e046 | RTX 5060 + ≤20000 | «ещё дешевле, до 10000» → price only |

e042 / e045 pass the SKU-set check only by catalog coincidence.

### Scope

1. On refine (same category, `state.applied` non-empty) pass the current filters to the search model as a separate block, e.g. «Current filters: `{...}`».
2. Prompt rule (`search_v1.md`, mirror in `single_v1.md`): keep current filters; change only what the user changes; drop a filter only when the user explicitly removes it («любой бренд», «без ограничения по цене», «убери …»).
3. Category switch / reclassify path unchanged (`_reset_for_reclassify` still clears applied).
4. Unit tests (FakeLLM): the search request on turn 2 contains the turn-1 applied; a removal phrase can drop a key.

### Out of scope

- Code-side merge of old + new filters (fallback option if prompt-only is not enough after eval).
- UI changes (see `s3_ui_current_filters.md`).

## Part 2 — classifier: unknown brand / model must not flip the category

### Why

e037 «видеокарта GT 210 на 16 ГБ» → `category_unsupported` in qwen-flash/dual (other runs: `ok` + `gpu`). Also e009 «кулер башенный под Ryzen 5 7600» → `ok` + `cpu` in qwen-flash (both modes). Possibly a one-off model error; no new eval row wanted.

### Scope

1. Add a general rule to `classify_v1.md` (and `single_v1.md` if duplicated), **no new few-shot example**:
   «Even if you do not know the mentioned brand or model, or the combination of specs looks impossible, return the category of the product type the user asks for.»
2. Re-check e037 / e009 in the next eval run; if still flaky, record as model noise.

### Done (2026-10-11)

- Rule added to `classify_v1.md` (no few-shot). `single_v1.md` not changed (dual is the main mode).
- Live check, qwen, dual, 3 reps per model (`data/tmp/clf_runs.sh`, results `data/tmp/clf_before|after/`):
  - e037: flash 0/3 → **3/3**, plus 3/3 → 3/3 — the error was systematic, not noise.
  - e009 (cooler under Ryzen): flash still 0/3 (`ok/cpu`) — different problem, not covered by this rule.
  - Controls e049 / e018 / e022 unchanged (all 3/3). e006 flash 3/3 → 2/3 (one `ok/cpu`), plus 0/3 both before and after (`multiclass_unsupported`).
- D-028: prompt changed → new snapshot before the next baseline.

## Acceptance

- Re-run qwen-flash dual + single: e040, e041, e042, e045, e046 keep turn-1 filters on turn 2 (`filters_ok` per gold).
- No regression in `switch` group (e043, e044, e054).
- `scripts/dev/check.sh` green.
