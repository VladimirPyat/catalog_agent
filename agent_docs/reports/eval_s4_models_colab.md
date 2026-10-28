# S4 eval — model comparison (Colab + local qwen), 2026-10-17

Dataset: draft v1, 63 cases (incl. e055–e063). Mode: dual. Snapshot: Colab bundle `4a8eddd`, local qwen `s4_run3` (same code).

## Scoring fix

The Colab bundle copied the **draft** CSV (bundle uses `DEFAULT_DRAFT` when no frozen dataset exists). New cases e055–e063 had empty `exp_count` / `exp_skus` there, so every model failed them on `set_ok`. Colab runs were re-scored locally against `data/eval/work/dataset_v1_work.csv` (oracle filled): `data/eval/results/colab_rescored/`. Fix needed in `dev/eval/bundle.py` (fill oracle or take the work file).

## Results (re-scored)

| Model | Case pass | p50 / case | Mean in-tokens | Notes |
|---|---|---|---|---|
| gemini-2.5-pro | 58/63 | 14.7 s | 22.8k | most accurate; slow on free tier (max 110 s) |
| gpt-4.1 | 55/63 | 2.6 s | 16.6k | fastest, fewest tokens |
| qwen-flash | 55/63 | 3.7 s | 25.3k | current default |
| qwen-plus | 54/63 | 6.4 s | 21.1k | |
| gpt-4.1-mini | 51/63 | 2.8 s | 18.1k | weak on category switches |
| gemini-2.5-flash | 33/63 | 7.2 s | 40.0k | **invalid run**, see below |

Latency is per case (multi-turn cases sum turns); Colab and local networks differ.

## Findings

1. **gemini-2.5-flash writes `a_eq` / `a_lte` instead of `$eq` / `$lte`** (204 `bad_op` tool results, up to 12 calls per turn, then `clarify/rephrase`). Gemini's OpenAI-compatible layer apparently renames schema properties that start with `$`. gemini-2.5-pro had 1 such call. Fix: accept op aliases in the validator (`a_eq`, `eq`, `_eq` → `$eq`, …) or rename ops in the tool schema. Then re-run flash.
2. **Self-narrowing after `get_options`** in strong models too: gpt-4.1 e057 (+`chipset=H610`), e061 (+`AFOX GT 710` → results instead of too_many); qwen-plus e035 (+`B550 mATX`); gemini-pro e063 (`brand=AMD` + `series=Core i5` → empty). The model picks facet values itself instead of returning clarify.
3. **Category switch**: qwen flash/plus and gemini-pro pass all switch turns; gpt-4.1 fails e058/t2 (stays in cpu), gpt-4.1-mini fails e044/t2, e054/t2, e055/t2 (stays in cpu). The refine/switch prompt was tuned on qwen.
4. **e006** («что лучше купить сейчас, а что подождать»): 5 of 6 models answer `multiclass_unsupported`, gold says `out_of_scope`. Gold or acceptance rule to decide.
5. **Invalid values (e059–e063)**: mixed across models (qwen-flash fails e059/e061, gemini-pro e059/e063, gpt-4.1 e061); ticket `s4_ignore_invalid_filter_values` stands.
6. Remaining fails are the known manual accepts (extra `platform=AMD`, `integrated_graphics`, dropped implied AM4/DDR4).

Raw analysis: `data/tmp/all6_analysis.txt`.
