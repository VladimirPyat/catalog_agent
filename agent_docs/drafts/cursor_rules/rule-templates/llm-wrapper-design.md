---
description: >-
  Planner template for LLM wrappers — transport vs task configs (not dogma).
  Use when designing LLM/OCR/assistant layers in plans/contracts.
globs: agent_docs/plans/**/*,agent_docs/contracts/**/*
alwaysApply: false
---

# LLM WRAPPER DESIGN (Planner template)

**Role:** @Planner when a stage needs LLM / VL / tool-calling agents.  
**Context:** Secrets → `invariants.mdc`. Paths → `paths-access.mdc`. Concrete Stage 2A instance → `agent_docs/contracts/llm_engine.md`.

**This is a starting template, not dogma.** Simplify for one-off scripts; add a provider registry / multi-agent bus only when the product clearly needs it.

## Default two layers

1. **Transport (OpenAI-compatible client)**  
   - One client for chat / vision / (later) tools.  
   - **`retries`** (default 3): retry transient errors; log + raise after exhaustion.  
   - Factory loads by **task name** only when possible.

2. **Task config (“agent under a job”)**  
   - One YAML (or equivalent) per use-case: OCR label, site assistant, sommelier, …  
   - Holds: provider block (**inline** — no registry unless multi-provider routing is required), model, modality, temperature, **retries** override, **output shape**, link to **versioned prompt** file (markdown), task-specific knobs (tools, structured output, …).  
   - Different jobs → different configs + prompts; do not overload one mega-prompt.

## Env vs config

| Lives in `.env` | Lives in config / task YAML |
|-----------------|------------------------------|
| API keys only (`OPENAI_API_KEY`, `QWEN_API_KEY`, …) | `base_url`, model, retries, prompts paths, output schema |

Missing key at engine create → **fail fast** (`ValueError`), no silent fallback.

## When planning

- Put the pattern in Phase A **contracts** + note in `plans/`; declare deps in instructions.  
- Prefer adapters to existing domain ports (e.g. OCR → `recognize → list[str]`) over leaking LLM types into the rest of the app.  
- Deviate deliberately: document *why* in the contract if you collapse layers, add a registry, or skip retries.

**Constraints:** Do not invent live secrets; do not put keys in YAML or contracts.
