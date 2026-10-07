# Contract: taxonomy

Status: DRAFT (Architect v3)

- Purpose: the only view of the catalog the LLM gets, and the rulebook the validator applies to tool calls.
- Input: DB + category config.
- Output: `data/taxonomy/taxonomy.json` + content hash. Per category: slug, label, attributes [{key, label, type str|num|enum, unit, values [{value, count}] or range {min, max}, important, refiner}], thresholds, relax order, synonyms.
- Validator: input {category, filters}; output ok, or error {field, reason, allowed values}.
- Success check: each value matches ≥ 1 product; each product reachable by ≥ 1 value; unknown keys/values rejected.
- Open points (S0): JSON shape; prompt digest size; tags added at S5.
