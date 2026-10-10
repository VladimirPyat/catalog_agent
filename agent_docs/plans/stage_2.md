# Stage 2 — Agent on simple requests (LLM + tool loop)

Status: INSTRUCTIONS_READY (2026-10-10, Phase A ✅). Masterplan v3.2 row S2. Depends on S1 DONE (`tools_api` + `taxonomy` STABLE). Instructions → `coder_2.md`, `tester_2.md`. Live query pack → `agent_docs/drafts/stage_2_live_queries.md`.
Changelog:
- pass 1 (2026-10-10): frozen dialog decisions — dual-call agent (B) with A↔B config switch; pre-agent input gates; classifier + search finish protocol; template user messages; no pydantic-ai; scenarios in `manuals/agent_scenarios.md`.
- Phase B (2026-10-10): user ✅; instructions READY; S2 test scope = control-flow (not deep catalog); query pack drafted.
- Pack rev 3 (2026-10-10): primary tests = real LLM + stubbed catalog counts; FakeLLM offline-only.

## 0. Scope

Masterplan S2 exit: agent picks category + filters for simple exact/incomplete requests, asks when underspecified, never invents products. Verified by live pytest on 15–20+ queries; product ids ⊂ DB; trace review.

**In scope**

- `src/llm/` — OpenAI-compatible transport + task configs (`config/llm/`).
- `src/agent/` — orchestration (modes `dual` | `single`), session state in code, template replies, JSONL traces (`data/traces/`).
- `config/agent.yaml` — thresholds, step cap, mode, JSON retries (not provider keys).
- Versioned prompts under `src/llm/prompts/`.
- Offline unit tests around the model; live tests in `tests/live/`.
- Human scenario table in `manuals/agent_scenarios.md`.

**Out of scope**

- Web UI / chat API (S3); eval dataset freeze (S4); name search, tags, compatibility (S5).
- Nearest-match / `compromise` delivery; pydantic-ai; free-form LLM user messages (Q&A later).
- Show-as-is button on too_many (deferred).
- Filling complete `slug_alt` dictionaries (optional improvement; empty alts OK for MVP).

## 1. Architecture (frozen)

### 1.1 Modes (`config/agent.yaml` → `mode`)

| Mode | Behaviour |
|---|---|
| `dual` (default, B) | Pre-gate → classifier LLM (structured) → on `ok` + category → search LLM tool loop → `finish` |
| `single` (A) | Same gates; one LLM call with merged prompt + category list + search tools (cheap A/B experiment) |

Prompt construction is code-driven (formatted templates + dynamic `category_list` / filter schemas). Switching modes must not require rewriting catalog tools.

### 1.2 Pre-agent gate (no LLM)

Stub rules (extend later):

1. No usable text (empty / whitespace) → reply `bad_input` (template).
2. Message parses as a JSON **object** (`json.loads` → `dict`) **or** looks like base64 payload → `abuse_suspect` (template).
3. Else → pass to agent.

Dictionary/regex alone cannot classify catalog queries (e.g. `gpu rtx 4040 8gb`); that is the classifier’s job.

### 1.3 Classifier (dual mode, step 1)

- Structured output only — **no** free-form user-facing `message`.
- Align category with DB/taxonomy **`slug`** (not a parallel id). Prompt includes `category_list`: `{slug, label, slug_alt, product_count}` from code.
- Proposed schema (names final in contract `agent_reply` / prompts):

```json
{
  "disposition": "ok | out_of_scope | category_unsupported | multiclass_unsupported",
  "category": "<slug> | null"
}
```

| disposition | category | Next |
|---|---|---|
| `ok` | required slug ∈ taxonomy | search phase |
| `out_of_scope` | null | stop, template |
| `category_unsupported` | null (or unknown slug treated as unsupported) | stop, template + available list |
| `multiclass_unsupported` | null | stop, template; next user turn → phase 1 again |

`bad_input` / `abuse_suspect` are **not** classifier outputs (pre-gate). Clear hack intent after gate → classifier may still return a disposition that maps to `abuse_suspect` if the model flags it; primary abuse path is the gate.

`scope` / `kind` are **not** separate public fields — use `disposition` + `category` (slug).

### 1.4 Search agent + finish protocol

- Code owns session memory: last valid `search_with_filters` (`category`, `applied`, `count`); `ids` from `get_products` when delivering; `clarify_used: bool`.
- LLM sees tool summaries (count, applied, options, suggest) — not full product dumps.
- Catalog tools: inject filter schemas for the fixed category (S1: `filters_by_category` may be injected by code, not necessarily a model call). Tools: `search_with_filters`, `get_options`, `get_products`, plus terminal tool/structured **`finish`**.
- Step cap (`step_cap`, default 6) = safety fuse; almost never the happy path in dual mode.

**`finish` payload (proposed)**

```json
{
  "reason": "goal_reached | max_attempts",
  "outcome": "results | clarify",
  "clarify_reason": "too_many | empty | rephrase | null"
}
```

No model-written user `message`. Code maps `(status, reason)` → template text from manuals/table.

| Signal | Code behaviour |
|---|---|
| Valid `finish` + `outcome=results` | Deliver stored ids (cap `max_ids`); products only from executor |
| Valid `finish` + `outcome=clarify` | D-006 ask_user → public `clarify` + options from last `get_options` / taxonomy |
| `reason=max_attempts` or step cap without finish | Synthesize finish from memory + same deliver/clarify policy |
| Invalid structured JSON | Up to `json_retries` (default 2) re-asks; then `error` |

### 1.5 Deliver / clarify policy (code)

| Condition | Public status |
|---|---|
| `1 ≤ count ≤ max_results` | `results` |
| `count > max_results` and not `clarify_used` | `clarify` (`too_many`); set `clarify_used` |
| `count > max_results` and `clarify_used` | `results` (top `max_ids`) |
| `count == 0` | `clarify` (`empty`); stay in category first |
| After empty refine with **zero** extracted filters | re-run phase 1 (classifier) on same text |
| Repeated empty → redirect to phase 1; still empty → wait for new user query | as scenarios |
| New user query after `results` (post too_many deliver) | phase 1 again |
| Refine same category with ≥1 filter from model | stay phase 2 |

Numeric filter semantics (search agent): one number without from/to synonyms → `$eq`; two numbers → `$gte`/`$lte` range. Multi-value `$in` at model discretion (S1). Typo fix only when unambiguous (few-shot in prompt); validator `suggest` helps.

### 1.6 User-facing messages

All statuses use **Russian templates** keyed by status (+ reason). LLM does not generate `message` until a future Q&A mode. Templates live with human docs (`manuals/agent_scenarios.md`) and/or a small code map loaded from config/strings — implementation detail for @Coder; wording SSOT for humans = manuals.

### 1.7 Config

**`config/agent.yaml`** (new; no secrets):

```yaml
mode: dual                    # dual | single
max_results: 10
max_ids: 20
step_cap: 6
json_retries: 2
# availability_order for get_products — default in_stock, on_order, out_of_stock (S1)
```

**`config/llm/`** — provider registry + task YAMLs (`classify`, `search` or `agent`); keys only in env. Default provider: **openai** (registry default model). Transport retries separate from `json_retries`.

Optional later: primary/backup provider — not required for S2 MVP.

### 1.8 Trace

One JSONL line per **user turn** under `data/traces/`: prompt versions, classifier + search tool calls/results, state snapshot, tokens, latency. Never log API keys.

## 2. Modules to implement

| Piece | Path | What |
|---|---|---|
| Agent config | `config/agent.yaml`, load in `src/core/` or `src/agent/config.py` | thresholds + mode |
| LLM providers | `config/llm/providers.yaml`, `config/llm/*.yaml` | registry + tasks |
| LLM client | `src/llm/` | OpenAI-compatible chat + tools; transport retries; structured parse + `json_retries` loop |
| Prompts | `src/llm/prompts/` | classify + search (versioned markdown); category list injected by code |
| Agent orchestrator | `src/agent/` | gate → classify/search → finish → template reply; dual/single |
| Templates | `src/agent/` (or shared) | status → Russian message |
| Trace writer | `src/agent/` | JSONL per turn |
| Tool schema cap | `src/catalog/schemas.py` if needed | `limit` maximum = `max_ids` when building schemas |
| Docs | `manuals/architecture.md`, `configuration_guide.md` | @Coder updates when implementing |
| Domain rule draft | `agent_docs/drafts/cursor_rules/rules/agent-runtime.mdc` | @Planner in Phase B or with instructions |

No new top-level folders. No new Python dependencies (no pydantic-ai).

## 3. Contracts

| Contract | Action |
|---|---|
| `agent_reply` | REFINED in S2 — statuses, templates, state, finish mapping |
| `llm_engine` | NEW DRAFT → REFINED in S2 — transport, tasks, retries |
| `tools_api` | STABLE; S2 notes: inject filters, `max_ids` on schema, no new tools required for MVP (`finish` is agent-level, not catalog executor) |
| `taxonomy` | STABLE; S2 uses `slug` + `slug_alt` in prompts; value synonyms still open (optional fill of alts) |

## 4. Tests (intent)

**Primary (live):** real LLM for classify + search tool-calling + stubbed catalog/`run_tool` with **hardcoded counts** per row in `agent_docs/drafts/stage_2_live_queries.md`. One expected status and one tool/`finish` sequence per case — **no forks**. S1 owns catalog depth; FakeLLM only for thin offline units (gate/templates/policy).

Pytest live is the main S2 signal; browser HITL → S3.

## 5. Done when

- Agent turn API (in-process) returns `agent_reply` for all frozen scenarios.
- `mode: dual` works; `mode: single` callable for experiment.
- Live suite green with real keys; traces written; `scripts/dev/check.sh` green for offline; live via `scripts/dev/test_live.sh`.
- Contracts `agent_reply` + `llm_engine` → STABLE after TEST_PASS.
- Manuals scenarios published; architecture/configuration updated by @Coder.

## 6. Decisions log (user, S2 dialog 2026-10-10)

- Dual (B) primary; A via merged prompt; config A↔B from day one.
- C / bert refine check deferred.
- Pre-gate bad_input / abuse_suspect stub; classifier uses disposition + category slug.
- Messages = templates; no LLM prose until Q&A.
- finish + code-owned search memory; step_cap safety; json_retries=2.
- max_results=10, max_ids=20, step_cap=6.
- Show button deferred; no reset button; 0 filters → phase 1.
- Empty: stay category first; repeated empty → phase 1.
- Multiclass → stub + return to phase 1.
- No nearest/compromise; no pydantic-ai.
- One JSONL per user-turn; default provider openai.
- Human scenarios in `manuals/`.

## 7. Carry-over

- S3: UI for statuses, optional Show button, session cookie.
- S4: large eval set; provider bake-off.
- S5: name search, compatibility tools, Q&A messages.
- @Architect: masterplan still lists `compromise`; obsolete for MVP (note only — Planner does not edit masterplan).
- Optional: enrich empty `slug_alt` in category YAML for better classification.
- Live query list: agree in parallel with implementation (see progress / chat).

## 8. Phase A / B

Phase A ✅ 2026-10-10. Phase B instructions READY. Testing scope: agent disposition/status/tool-sequence (S1 owns catalog depth; S3 UI integration; S4 dataset). Live cases → `agent_docs/drafts/stage_2_live_queries.md`.
