# Ticket: run S4 eval from Google Colab; pick non-blocked LLM providers

Status: OPEN — input for @Planner when planning Stage 4.  
Created: 2026-10-10 (user, at S2 sign-off).

## Context

- The dev host is region-blocked for openai (403), nvidia (451) and gemini (400 `User location is not supported`). Only qwen (DashScope intl) works; details in `agent_docs/drafts/llm_models_available.md`.
- Production will run on a **European server**, where these blocks should not apply.
- qwen is on a **free quota**; tokens may run out during a large eval.
- S2 default switched to `provider: qwen`, model `qwen-plus` in `config/llm/{classify,search,single}.yaml`.

## Proposal

1. Prepare the S4 eval runs in **Google Colab** format (notebook or a thin launcher around `python -m dev.eval …`) so model comparison runs from a region without blocks.
   - Keys via Colab secrets, never in the notebook.
   - Results exported back as files compatible with `data/eval/results/`.
   - Location (user, 2026-10-10): notebooks go under `dev/` (dev-only, not needed by the app), e.g. `dev/eval/notebooks/` — not a root `notebooks/` folder. Exact path + tracked/outputs-stripped policy to confirm with @Planner before S4 and add as a `Project folders` row.
2. Model shortlist for comparison: candidates that passed the JSON smoke via the qwen endpoint — `qwen3.8-flash`, `qwen3.8-max`, `qwen3.7-plus`, `deepseek-v4.1-flash`, `glm-5.3`, `kimi-k3` — plus openai / gemini / nvidia once reachable from Colab. User is also looking for other non-blocked providers (e.g. kimi, glm directly).
3. Tool calling is proven only on `qwen-plus` (S2 live pack); each candidate needs the S2 live pack before the full eval.

## Related follow-ups

- Gemini default model id `gemini-2.0-flash` — recheck from a non-blocked host.
- LLM client retries non-transient 403/451 — only adds latency.
