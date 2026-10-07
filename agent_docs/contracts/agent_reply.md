# Contract: agent_reply

Status: DRAFT (Architect v3)

- Purpose: the single shape the agent returns to the UI and to eval.
- Input: user text + session state {category, filters, tags, history}.
- Output: {status results|clarify|compromise|out_of_scope, message (Russian), options [{label, value, count}], products [executor output only], state (after the turn), trace_id}.
- Errors: LLM/provider failure → status `error` with a user-safe message; trace keeps details.
- Success check: product ids ⊂ DB; options come from executor/taxonomy; every turn has a trace line.
- Open points (S2): state operations; whether `error` is a public status.
