# Tester instructions — Stage 2 (LLM + agent)

Status: **DRAFT — WAITING user ✅ on Phase A**. Not INSTRUCTIONS_READY until Phase B is approved.
Plan → `agent_docs/plans/stage_2.md`. Contracts → `agent_reply`, `llm_engine`. Scenarios → `manuals/agent_scenarios.md`.
Run mode: offline tests in sandbox; **live tests need network** (`scripts/dev/test_live.sh` / `pytest -m live`). Prefer Auto-review Run Mode while iterating live, then revert.

## Context

@Coder delivers `src/llm/`, `src/agent/`, configs, prompts, template replies, traces. Catalog tools are S1 STABLE — reuse integration fixtures / real DB as appropriate. Do not implement product code; only tests + `agent_docs/reports/test_2.md`.

## Offline (`tests/unit/`, parts of `tests/integration/`)

Cover without network:

- Pre-gate: empty → `bad_input`; JSON object / base64-like → `abuse_suspect`.
- Template selection for each public status/reason.
- finish + memory → `results` / `clarify` / max_attempts synthesis (fake LLM / stub client).
- Policy: max_results=10, one too_many clarify then deliver; empty stays in category; zero filters → classify again.
- Config load for `config/agent.yaml` and llm task wiring (keys may be dummy if client not called).
- Product ids in replies only from stubbed executor / real executor with fixed filters — never from model text.
- Dual vs single mode switch does not crash (single may be thin smoke).

## Live (`tests/live/`, `@pytest.mark.live`)

- Provider smoke: default openai (or configured) returns structured classify or a tool call.
- Scenario pack **15–20+** queries aligned with `manuals/agent_scenarios.md`: at least one gibberish/off-topic; category_unsupported; multiclass stub; too_many; empty; happy path results; refine same category; category switch via 0-filters; abuse-like JSON. Filter variants 2–3 where useful. >20 OK.
- Assert: status family; category slug when expected; ids ⊂ DB; no hang; catalog queries do not return code/jokes as success.
- Trace file/line exists per turn (`trace_id`).
- Timeouts via pytest-timeout as already configured.

Pass rule (S2): suite green; critical scenarios (S1,S2,S3,S4,S6,S7,S15) stable across a single live run; flaky provider → note in report, do not silently skip.

## Report

Write `agent_docs/reports/test_2.md` (pass/fail, commands, counts). Append progress via parent habit if required.

## Out of scope

- Browser / TestClient UI (S3).
- Full eval dataset (S4).
- Changing prompts for product “quality” beyond failing assertions — file bugs for @BugFixer / prompt tweak via @Coder.
