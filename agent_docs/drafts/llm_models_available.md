# LLM providers and models reachable from the dev host

Checked 2026-10-10 with `scripts/llm_probe/list_models.py <provider> [model]` (lists `/models`, then one JSON-mode call: `{"ok": true, "category": "gpu"}` for «видюха 5070»).

## Providers

| Provider | Configured model | Result from this host |
|---|---|---|
| openai | `gpt-4o-mini` | blocked: 403 `unsupported_country_region_territory` |
| nvidia | `meta/llama-3.1-70b-instruct` | blocked: 451 Unavailable For Legal Reasons |
| gemini | `gemini-2.0-flash` | blocked: 400 `User location is not supported` (the earlier 404 on this model id masked the same block; model list unavailable) |
| qwen (DashScope intl) | `qwen-plus` | works; 99 models on `/models`, incl. third-party (deepseek, glm, kimi) |

## Models passing the JSON smoke call (via qwen endpoint)

`qwen-plus` (current default for S2 live), `qwen3.8-flash`, `qwen3.8-max`, `qwen3.7-plus`, `deepseek-v4.1-flash`, `glm-5.3`, `kimi-k3`.

Candidates for the S4 model comparison. Smoke = JSON mode only; tool calling was proven on `qwen-plus` only (S2 live pack 24/24 ×3).

## Follow-ups (not S2 blockers)

1. ~~`config/llm/*.yaml` default provider is openai~~ — done 2026-10-10: all tasks switched to `qwen` / `qwen-plus`. S4 Colab + model choice → `agent_docs/drafts/tickets/s4_eval_in_colab_and_llm_choice.md`.
2. `gemini` default model id `gemini-2.0-flash` may be outdated; recheck from a host where gemini is reachable.
3. LLM client retries 403/451 (non-transient) — only adds latency.
