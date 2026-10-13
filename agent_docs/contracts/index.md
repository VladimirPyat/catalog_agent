# Contracts index

| Contract | Boundary | Stage | Status |
|---|---|---|---|
| [catalog_csv](catalog_csv.md) | catalog_prep → extract / db | S0 | REFINED in stage S0 |
| [taxonomy](taxonomy.md) | taxonomy → agent (prompt) and validator | S0, S1 | STABLE (S1 TEST_PASS 2026-10-09) |
| [tools_api](tools_api.md) | agent → executor | S1 | STABLE (S1 TEST_PASS 2026-10-09); CR-001 `availability_order` amendment withdrawn 2026-10-13 → ticket `s4_agent_cleanup_cr001` |
| [agent_reply](agent_reply.md) | agent → api/web, eval | S2, S3 note | REFINED in stage S2; CR-001 fix_005 error/trace/ids withdrawn 2026-10-13 (→ ticket `s4_agent_cleanup_cr001` / stage 3.1); fix_007 no classifier on refine (2026-10-12); fix_008 category label in message templates (2026-10-13) |
| [llm_engine](llm_engine.md) | agent / jobs → LLM providers | S2, 3.1 | REFINED in stage 3.1 (2026-10-13): `LLM_PROVIDER` env override + `llm.probe`; REFINED in stage S2; CR-001 retry policy (done in `efa325e`) |
| [chat_api](chat_api.md) | browser/bot → ChatService → agent | S3, 3.1 | REFINED in stage 3.1 (2026-10-13): quota, loop cap, length cut, results ownership, trace gate, Origin check, flags, startup checks; REFINED in stage S3; fix_006 UI pack noscript/chips/«Прайс» URL link (2026-10-12) + A1 selection block only after clarify; fix_008 chip toggles `remove_filter(s)` + `ChatMessage.category_label` + console logging (2026-10-13); CR-001 fix_005 API-only rev (2026-10-13): card placeholders, snapshot failure → no link, `db_price_range` narrow catch, route modules — awaiting fix_005 TEST_PASS |
| [eval_dataset](eval_dataset.md) | eval data → runner; run results | S4 | REFINED in stage S4 (2026-10-11, Phase A — waiting ✅) |
| [db_schema](db_schema.md) | db import → executor / taxonomy | S0 | APPROVED (S0, built in S0-B) |
