# Contract: eval_dataset

Status: DRAFT (Architect v3)

- Purpose: frozen, versioned set of real queries with gold labels; input of the eval runner.
- Item: {id, source {type, url, date}, kind, turns [{user text, expected status (e.g. clarify), gold tool-call JSON}], expected final result {category, filters, status, anchor product ids or min count}, catalog ref (price-list date, taxonomy hash), labeling {model, reviewer, date}}.
- Runner output: per item verdict + metrics; run report.
- Self-check: mutation operators randomly alter gold labels or predictions (drop/replace a filter, change category, change status); the scorer must mark them as failed.
- Open points (S4): exact format, labeling workflow (LLM pre-label + human review), dev/holdout split, metrics, pass rule, repeat count.
