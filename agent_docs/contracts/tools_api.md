# Contract: tools_api

Status: DRAFT (Architect v3)

- Purpose: what the agent can ask the catalog; same calls are used by eval to replay gold labels.
- Input: tool name + JSON args, e.g. {category, filters {key: {op: value}}, limit}; ops `$eq`, `$in`, `$gte`, `$lte`.
- Output: {count, status ok|too_many|empty, options [{value, count}], products [{id, name, brand, price, availability, attributes}], relaxed [{key, from, to}]}.
- Errors: validation error from taxonomy returned as a structured observation (field, reason, allowed values); never an exception to the model.
- Success check: tests per operator and status on the real DB.
- Open points (S1): tool list (`search`, `get_options`, `get_products`, `find_nearest`), signatures, thresholds, name/brand token match.
