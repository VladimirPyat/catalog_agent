# Ticket: agent-side CR-001 cleanup (moved out of fix_005)

Status: DRAFT (2026-10-13, @Planner). Owner: eval/agent track, **after deploy** (stage 3.1). Agent change → D-028 applies: new agent snapshot + S4 eval re-run.
Origin: `agent_docs/reports/code_review_001.md` (CR-001). User decision 2026-10-13: `fix_005` is API-only; the agent items below move here unchanged in substance. The 2026-10-11 contract text for these items was removed from `agent_reply` / `tools_api` / `chat_api` and lives only here until this ticket is planned.

## Items

### IMP-1 — reset search memory on public `error`

- Where: `src/agent/orchestrator.py` `handle_turn` — `except StructuredParseError` / `except Exception` set only `state.phase = "classify"` before `finish_reply("error")`.
- Want: call `_reset_for_reclassify(state)` (category, applied, count, ids, options, `clarify_used`) before `finish_reply("error")` on both paths, so `AgentReply.state` does not carry stale search fields. Consider narrowing the broad catch (transport / parse errors → `error`; programming errors → log + re-raise or safe `error`).
- Contract to update when planned: `agent_reply` § Errors + Success check.

### IMP-6 — `availability_order` from `config/agent.yaml` on the agent tool path

- Where: `src/catalog/tools.py` `run_tool` → `executor.get_products` uses the executor default; `AgentConfig.availability_order` is applied only by the API results snapshot.
- Want: optional `ToolContext.availability_order` passed to `get_products`; wired from `AgentConfig.availability_order` at runtime build (`src/api/deps.py` / `AgentRuntime`). Default order unchanged when unset.
- Contract to update when planned: `tools_api` § Dispatcher (`ToolContext` fields) + `get_products` order note.

### NICE-3 — remove unused `OptionItem`

- Where: `src/agent/models.py` `OptionItem` (no consumers; public `options` are `get_options` facets).

### IMP-4 (agent part) — full vs public product ids

- Problem: the HTML results table re-queries the DB (`find_product_ids` in `src/api/chat_view.py`) because the agent keeps only `≤ max_ids` ids. After fix_005 a re-query failure drops the table link (API part done there).
- Want (2026-10-11 design, revisit before planning): on `results` deliver the code fetches the full ordered id list once (`availability_order`, `limit = min(count, results_snapshot_max_rows)`); `AgentReply.products` = first `max_ids`; compact public `reply.state` (no long id list); ChatService persists the in-memory full ids; the API table builds rows from stored ids (no re-query); fetch failure → `error`.
- Contracts to update when planned: `agent_reply` (State / ids), `chat_api` (Results snapshot, ChatService persistence, `results_snapshot_max_rows` read by the agent runtime).

### IMP-9 (agent part) — Russian docstrings

- `src/agent/orchestrator.py` helpers flagged in CR-001 (lines ~190 / 205 / 233 at review time) and any agent symbols touched by this ticket.

## Not here

- IMP-2 (trace write failure → `error`) → stage 3.1 logging.
- NICE-1 → done in `efa325e`.

## Done when

Items implemented with offline unit tests, `scripts/dev/check.sh` green, combined S4 eval re-run recorded (D-028), contracts refined.
