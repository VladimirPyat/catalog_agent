# Contracts index

| Contract | Boundary | Stage | Status |
|---|---|---|---|
| [catalog_csv](catalog_csv.md) | catalog_prep → extract / db | S0 | REFINED in stage S0 |
| [taxonomy](taxonomy.md) | taxonomy → agent (prompt) and validator | S0, S1 | STABLE (S1 TEST_PASS 2026-10-09) |
| [tools_api](tools_api.md) | agent → executor | S1 | STABLE (S1 TEST_PASS 2026-10-09); CR-001 ToolContext `availability_order` (2026-10-11) |
| [agent_reply](agent_reply.md) | agent → api/web, eval | S2, S3 note | REFINED in stage S2; CR-001 fix_005 error/trace/ids (2026-10-11) |
| [llm_engine](llm_engine.md) | agent / jobs → LLM providers | S2 | REFINED in stage S2; CR-001 retry policy (2026-10-11) |
| [chat_api](chat_api.md) | browser/bot → ChatService → agent | S3 | REFINED in stage S3; CR-001 fix_005 snapshot/cards (2026-10-11) |
| [eval_dataset](eval_dataset.md) | eval data → runner; run results | S4 | REFINED in stage S4 (2026-10-11, Phase A — waiting ✅) |
| [db_schema](db_schema.md) | db import → executor / taxonomy | S0 | APPROVED (S0, built in S0-B) |
