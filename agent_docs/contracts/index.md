# Contracts index

| Contract | Boundary | Stage | Status |
|---|---|---|---|
| [catalog_csv](catalog_csv.md) | catalog_prep → extract / db | S0 | REFINED in stage S0 |
| [taxonomy](taxonomy.md) | taxonomy → agent (prompt) and validator | S0, S1 | STABLE (S1 TEST_PASS 2026-10-09) |
| [tools_api](tools_api.md) | agent → executor | S1 | STABLE (S1 TEST_PASS 2026-10-09); S2 notes in stage_2 / agent_reply |
| [agent_reply](agent_reply.md) | agent → api/web, eval | S2 | REFINED in stage S2 (2026-10-10) |
| [llm_engine](llm_engine.md) | agent / jobs → LLM providers | S2 | REFINED in stage S2 (2026-10-10) |
| [eval_dataset](eval_dataset.md) | eval data → runner | S4 | DRAFT (Architect v3) |
| [db_schema](db_schema.md) | db import → executor / taxonomy | S0 | APPROVED (S0, built in S0-B) |
