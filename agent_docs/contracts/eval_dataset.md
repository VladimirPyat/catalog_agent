# Contract: eval_dataset

Status: REFINED in stage S4 (2026-10-11, Phase A draft — waiting for user ✅).
Changelog:
- Architect v3 draft: item = query + gold tool-call JSON + expected final result (anchor ids / min count); mutation check.
- S4 Phase A (2026-10-11): CSV, one row per turn; expected result = SKU set (`source_id`) from an SQL oracle over the catalog CSV; separate tool vs retrieval checks; run folder layout with resume; machine vs human result tables.

- Purpose: frozen, versioned set of user queries with gold labels (input of the eval runner) and the shape of run results.
- Producer: @Planner draft → `dev/eval fill-oracle` / `validate` / `freeze` → user review. Consumers: `dev/eval` runner + scorer (locally and in Colab), human reviewers.
- Catalog binding: `price_list_date` + taxonomy sha256 in `manifest.json`; the runner refuses a DB whose taxonomy hash differs.

## Dataset file

`data/eval/dataset/v<N>/dataset_v<N>.csv`, UTF-8 with header, comma-separated, RFC 4180 quoting. One row per user turn; rows of a case are consecutive and ordered by `turn`.

| Column | Type | Rule |
|---|---|---|
| `case_id` | str | `e001`…; same for all turns of a case |
| `turn` | int | 1, 2, … |
| `scenario` | str | S2 scenario id `S1`…`S15` |
| `group` | str | `gate` \| `out_of_scope` \| `unsupported` \| `multiclass` \| `results` \| `too_many` \| `empty` \| `refine` \| `switch` \| `second_empty` |
| `split` | str | `dev` \| `holdout` |
| `source_type` | str | `s2_pack` \| `forum` \| `dataset_pattern` \| `derived` |
| `source_ref` | str | URL or S2 id; may be empty for `derived` |
| `user_text` | str | Russian, verbatim (typos/slang kept); empty string allowed only for `gate` |
| `exp_status` | str | `agent_reply.status` |
| `exp_reason` | str | `too_many` \| `empty` \| `rephrase` \| empty |
| `exp_disposition` | str | classifier disposition if the classifier must run on this turn, else empty |
| `exp_category` | str | slug for search turns (and for `ok` disposition), else empty |
| `exp_filters` | JSON object | canonical filters of the agent's final `search_with_filters` on this turn (`{key: {op: value}}`, keys/ops per taxonomy, `{}` = whole category); empty for non-search turns |
| `exp_get_products` | `yes` \| `no` \| empty | whether `get_products` must run; empty for non-search turns |
| `exp_sql` | str | `SELECT source_id FROM <slug> WHERE …` over the CSV oracle tables; empty for non-search turns |
| `exp_count` | int | filled by `fill-oracle` (rows of `exp_sql`) |
| `exp_skus` | str | filled by `fill-oracle`: `source_id` values joined by `;`, sorted |
| `notes` | str | free text (why, slang meaning) |

Rules:
- Search turn = `exp_category` non-empty and `exp_status` ∈ {`results`, `clarify`} with reason `too_many` / `empty`.
- `results` → 1 ≤ `exp_count` ≤ `max_results` (10), `exp_get_products = yes`; `too_many` → `max_results` < `exp_count` ≤ 25, `exp_get_products = no`; `empty` → `exp_count = 0`, `exp_get_products = no`.
- No seeded sessions: turn 1 starts from an empty session.

`manifest.json`: `{version, created, cases, turns, sha256 (of the CSV), price_list_date, taxonomy_sha256, reviewer, review_date}`.

## SQL oracle

- Tables: one per category slug, loaded from `data/catalog_ready/<slug>.csv` into in-memory SQLite; columns = CSV headers; numeric cells REAL, `true`/`false` → 1/0, empty → NULL.
- Allowed statement: a single `SELECT source_id FROM <slug> …` (no `;`, no DML/DDL, no `ATTACH`/`PRAGMA`); anything else → error.
- Gate (`validate`): for every search turn, executor result of (`exp_category`, `exp_filters`) mapped to `source_id` == SQL set; `exp_filters` passes `validate_filters`.

## Run results

Folder: `results/<provider>/<model_slug>/<dataset_version>/` (Colab: under `MyDrive/catalog_agent/`; locally copied to `data/eval/results/`).

| File | Content | Write mode |
|---|---|---|
| `turns.jsonl` | one line per case attempt: `{case_id, attempt, started, provider, model, snapshot_id, turns: [{turn, user_text, reply {status, reason, message, category, applied, count}, classifier, tool_events [{name, arguments, result_status}], get_products_called, delivered_ids, delivered_skus, matched_ids, matched_skus, error}], run_error, tokens, latency_ms}` | append-only |
| `traces/` | agent JSONL traces of the run | append |
| `machine.csv` | one row per turn of the latest attempt: ids, expected vs actual status/reason/disposition/category, filters (JSON both), `filters_ok`, `filter_key_precision`, `filter_key_recall`, `gp_ok`, `set_ok`, `jaccard`, `precision`, `recall`, `delivered_ok`, `turn_pass`, `run_error` | regenerated from `turns.jsonl` |
| `human.csv` | long format: `case_id, turn, user_text, status, reason, message, applied, count, rank, source_id, name, price, availability, in_expected` (≤ 25 product rows per turn) | regenerated |
| `summary.md` + `run_meta.json` | metrics overall / per group / per category, `run_error` count, disagreement list (tool ok ≠ retrieval ok), snapshot id, dataset sha256 | regenerated |

Resume: a case is done when its latest attempt has `run_error = null`; done cases are skipped; others are retried. After `max_consecutive_errors` (default 3) provider errors the run stops.

Snapshot id = `bundle_meta.json` (git HEAD + dirty flag, sha256 of prompts, `config/agent.yaml`, `config/llm/*.yaml`, DB, taxonomy) — D-028.

## Checks (scorer)

| Check | Pass rule |
|---|---|
| `status_ok` | status and reason equal |
| `classifier_ok` | disposition + category equal (turns with `exp_disposition`) |
| `filters_ok` | canonical final `applied` == canonical `exp_filters` (validator canonical form; single-value `$in` ≡ `$eq`; `$in` compared as a set; numbers as float) |
| `gp_ok` | `get_products` called (incl. rejected `get_products_forbidden`) iff `exp_get_products = yes` |
| `set_ok` | `matched_skus` (all products of the final `applied`) == `exp_skus` |
| `delivered_ok` | `results`: delivered ⊆ expected, and equal when `exp_count ≤ max_ids` |
| `turn_pass` | all applicable checks pass; case passes when all its turns pass |

Rates exclude `run_error` turns. Mutation operators (drop/replace filter, change category, change status/reason, flip get_products, add/remove one SKU) must flip the corresponding check to fail.

## Errors

- Dataset row violating the rules above → `validate` error with `case_id`/`turn`.
- Taxonomy hash mismatch between manifest and DB → runner stops before any LLM call.
- Provider failure → `run_error` on the case (not an agent failure); case retried on next launch.

## Open points

- Holdout split: v1 is all `dev` (46 cases); holdout at S5 if no larger set appears (stage_4 § 3.3).
- Lookups `skus_by_ids` / `products_by_ids` in `src/catalog/` — ticket `s4_product_lookup` **deferred** (wait for S3). Until then: temporary helpers in `dev/eval/` only.
