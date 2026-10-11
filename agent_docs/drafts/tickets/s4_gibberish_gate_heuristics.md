# Ticket: gibberish / keyboard-mash heuristics (research)

Status: DRAFT (2026-10-11) — **deferred**. Origin: S4 discussion (empty vs abuse; soft ignore for mash).
Consumer: optional pre-LLM gate or cheap classifier feature; must not block real catalog queries.
Run mode: offline experiments first; no production NLP model required for the research spike.

## Why

Users (or cats/kids) may send nonsense like `ыщзваф ышвтфгшявы` or spaced junk `ф   я в  оч`.  
A plain dictionary reject fails: catalog language includes opaque tokens (`LGA1700`, `B650`, `RTX 5070`, SKUs, slang typos).

Need either:

- a curated allow-list of component lexicon + sockets/chipsets/models, or  
- a nonsense detector that tolerates alphanumerics / known patterns,

…and still leave real prompt-injection to the LLM (`abuse_suspect`).

## Scope (later)

1. Collect false-positive/false-negative samples from eval + HITL.
2. Spike 1–2 heuristics (e.g. vowel ratio, keyboard-row runs, lack of any catalog token regex) on held-out queries.
3. Document precision/recall; only promote a rule if catalog queries stay green.
4. Do **not** replace LLM injection classification with regex gibberish rules.

## Out of scope for now

- Shipping an NLP toxicity/injection model.
- Blocking users permanently from the gate.

## Acceptance (when revisited)

- Written spike report under `agent_docs/reports/` with recommended rule or “no rule”.
- If a rule ships: tests for mash → soft ignore and for `LGA1700` / `rtx 5070` → `ok`.
