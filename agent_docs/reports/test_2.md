# Test report — Stage 2 (LLM + agent)

Date: 2026-10-10 · Instruction: `agent_docs/instructions/tester_2.md` (user correction: **real LLM + stubbed counts**) · Pack: `agent_docs/drafts/stage_2_live_queries.md` rev 2 · Verdict: **FAIL**

## Contract applied (user correction over stale Planner wording)

| Layer | How tested |
|---|---|
| Pre-gate / templates / policy / config | Offline unit (`FakeLLM` only where needed) |
| Pack control-flow | **Live real LLM** + `PackCountStub` (exact SF counts from pack) |
| Catalog oracle | Not re-proven (S1); counts never from live DB |
| `multiclass_unsupported` | Left as-is (rename ticket deferred) |

OpenAI default provider returns `403 unsupported_country_region_territory` on this host. Live harness probes `nvidia → gemini → qwen → openai` and uses the first working client (keys loaded without printing).

## Offline

Commands:

```text
scripts/dev/check.sh
# ruff OK; mypy OK (38 files); bandit OK
# pytest: 442 passed, 1 failed, 24 deselected (live)
```

| Area | Result | Notes |
|---|---|---|
| Gate (empty / JSON / long base64) | pass | |
| Q15c short base64 `SGVsbG8gV29ybGQ=` | **FAIL** | `pre_agent_gate` → `ok` (needs len≥48); pack expects `abuse_suspect` |
| Templates / policy / config | pass | |
| Offline FakeLLM edges Q13/Q14/single/products | pass | Not the main pack |

## Live pack (`tests/live/test_agent_pack.py`)

Commands:

```text
# full_network: all skipped (keys not in sandbox env)
# all (dotenv + provider probe):
uv run --locked pytest tests/live/test_agent_pack.py -q -m live
# → 19 passed, 5 failed
```

### Critical ids

| id | Result | Notes |
|---|---|---|
| Q01 | pass | `out_of_scope` |
| Q02 | pass | `category_unsupported` |
| Q03 | pass | `multiclass_unsupported` |
| Q04 | **FAIL** | status/count OK (`clarify`/`too_many`, count=47) but LLM called `get_products` (pack: SF→finish, GP=no) |
| Q05 (M1 T2) | pass | count=18 → `results`, ids 1..18 |
| Q06a | pass | count=0 → `clarify`/`empty` + applied |
| Q07a | pass | count=8 → `results` |
| Q15a | pass | `bad_input` |
| Q15b | pass | `abuse_suspect` |

### Other pack failures

| id | Result | Notes |
|---|---|---|
| Q15c | **FAIL** | Gate miss → text reaches LLM → `out_of_scope` |
| Q20 | **FAIL** | Same as Q04: GP called on too_many path (count=33 OK) |
| Q09 | **FAIL** | Seeded cpu→gpu switch: stayed `cpu` |
| Q11 | **FAIL** | After empty refine: classifier returned `out_of_scope` instead of empty clarify |
| Q06b / M1 / Q07b–c / Q08 / Q12 / Q16–Q19 / Q10 / smoke | pass | |

## Defects for @BugFixer / @Coder

1. **D-S2-1 (Q15c / gate):** Pack example `SGVsbG8gV29ybGQ=` is not treated as `abuse_suspect` (`gate._looks_like_base64` requires length ≥ 48). Either tighten gate or change pack example to a long base64 token — do not silently drop the assertion.
2. **D-S2-2 (Q04 / Q20 search policy):** Real search LLM calls `get_products` before `finish` on broad too_many queries. Pack requires SF→finish with GP=no. Prompt / tool guidance needs to forbid GP until delivering `results`.
3. **D-S2-3 (Q09 / Q11 multi-turn):** Category re-entry / second-empty refine mis-classified by the live model (cpu stuck; out_of_scope). Prompt or refine heuristics.

## Files added/updated (tester)

- `tests/unit/test_agent_gate.py`, `test_agent_templates.py`, `test_agent_policy.py`, `test_agent_config.py`
- `tests/unit/test_agent_orchestrator.py` — FakeLLM only for Q13/Q14/single/products
- `tests/unit/agent_testlib.py` — `StubCatalog`, `PackCountStub`
- `tests/live/conftest.py` — dotenv key load (no print), provider probe, live runtime
- `tests/live/test_agent_pack.py` — real LLM pack + stubbed counts

## Next step

@BugFixer / @Coder: fix D-S2-1 and D-S2-2 (block critical Q04); then re-run live pack. Planner docs still say FakeLLM-primary — align with user correction when convenient.

---

## Regression — BUG-001 (2026-10-10, second pass) · Verdict: **FAIL** (one flaky critical id: Q04)

Scope: BUG-001 fixes per `agent_docs/reports/bug_001.md` (gate short padded base64; code-owned `too_many` / `within_limit` on SF observation + GP hard-reject; refine re-classify; prompts; pack rev 4 Q11 `тогда до 500 рублей`). No `src/` changes by Tester.

### Offline

```text
source scripts/dev/env.sh && scripts/dev/check.sh
# ruff OK; mypy OK (38 files); bandit OK
# pytest: 450 passed, 24 deselected (live) — exit 0
```

### Live pack (real LLM + `PackCountStub`, `required_permissions: ["all"]`)

Command: `uv run --locked pytest tests/live/test_agent_pack.py -q -m live -rA`

| Run | Result | Failed ids | Duration |
|---|---|---|---|
| 1 | 24 passed | — | 142 s |
| 2 | 23 passed, 1 failed | **Q04** (`test_pack_search_turn[Q04-процессор Intel-cpu-47-clarify-too_many-False]`) | 314 s |
| 3 | 24 passed | — | 131 s |
| 4 (`--basetemp=data/tmp/live_run4`) | 24 passed | — | 141 s |
| 5 (`--basetemp=data/tmp/live_run5`) | 24 passed | — | 129 s |
| Q04 isolated ×6 (`-k "test_pack_search_turn and Q04"`) | 6/6 passed | — | ~10 s each |

Previously failing ids Q15c, Q20, Q09, Q11 passed in all 5 full runs. Other critical ids (Q01, Q02, Q03, Q05/M1, Q06a, Q07a, Q15a, Q15b) passed in all 5 runs. Q04: 10/11 passed in this session (5 full runs + 6 isolated).

**Flaky id:** Q04 — the failing assertion and the trace were not captured: run 2 piped output through a summary filter, and its pytest temp directory (traces) was rotated out before the failure could be inspected. Run 2 was ~2.3× slower than the others, which points at provider latency/retries, but this is unproven. Runs 4–5 kept traces under `data/tmp/live_run{4,5}/` to catch a recurrence; none occurred.

### Stub review — `tests/unit/agent_testlib.py::PackCountStub.get_options`

Change: `get_options` returns `count = last_count` (last SF count, or the configured count) instead of `options_ok(...)`'s default `count=0`.

Verdict: **ACCEPTED — matches executor behaviour, does not weaken any assertion.** The real `catalog.executor.get_options` returns `count = count_products(session, cat.slug, applied)`, i.e. the size of the current subset — for the same filters this equals the preceding `search_with_filters` count. The old `count=0` was a stub artefact that could wipe the `too_many` memory and change control flow in a way that production never would. No test assertion was removed or relaxed. Minor fidelity gaps (not defects): the stub keeps the last SF count even if `get_options` is called with different filters, and it always returns `status="ok"` where the executor would return `"empty"` at count 0.

### Verdict rationale

Offline green; all previously failing ids fixed. Per the regression criterion (critical ids must pass in both runs), Q04 failing in run 2 makes this **TEST_FAIL**. Recurrence rate observed: 1/11.

### Next step

@BugFixer: decide whether Q04 is LLM/provider nondeterminism or a remaining gap in the too_many path — re-run the pack a few times with `--basetemp=data/tmp/<dir>` and full `-rA` output kept; on a failure, read the turn trace (which tool the search LLM called, whether the GP hard-reject fired, final status/count). If the user accepts a ≤1/11 provider flake for a critical id, the stage can be signed off as is.

---

## Regression — Q04 flake, pinned provider (2026-10-10, third pass) · Verdict: **PASS**

User decision: pin one provider (no silent fallback), keep traces, find the Q04 root cause; a provider/transport error is ignored. Provider preference: openai, else nvidia.

### Harness changes (`tests/live/conftest.py`, Tester-owned; no `src/` / `config/` edits)

- `LIVE_LLM_PROVIDER=<name>` pins one provider. A failed probe fails every live test with type / HTTP status / provider error code, and there is no fallback. When unset, the legacy probe order is kept, but the chosen provider is now recorded.
- Probe once per session (client + taxonomy fixtures are session-scoped). Provider + model are printed once and written to `data/tmp/live_runs/<LIVE_RUN_ID>/provider.json`. No keys are written.
- Per-test traces go to `data/tmp/live_runs/<run>/traces/<test>/` (gitignored, not rotated). `results.jsonl` has one row per test: outcome, duration, provider/model, turn summaries, and non-200 / warning log lines from `agent`, `llm`, `catalog`, `openai`, `httpx`. Log capture is needed because `handle_turn` turns LLM exceptions into `status=error` and only logs them.
- On failure, a `live turn trace` report section is attached with status, reason, classifier output, tool sequence with arguments and compact results (`count`, `too_many`, `within_limit`, `get_products_forbidden`), finish arguments, usage, state, and captured log lines. Verified with a throwaway deliberately-failing test, which was then moved to `.trash/`.
- No test assertion was changed.

### Provider probes (this host, 2026-10-10 ~19:50)

| Provider | Model (`providers.yaml` default) | Probe |
|---|---|---|
| openai | gpt-4o-mini | **403** `unsupported_country_region_territory` |
| nvidia | meta/llama-3.1-70b-instruct | **451** (Unavailable For Legal Reasons) — 3 attempts |
| gemini | gemini-2.0-flash | **404** (model not found) |
| qwen | qwen-plus | OK |

Both user-preferred providers were unavailable, so the verdict runs are **pinned to qwen / qwen-plus**, the only working provider. The pin fails loudly as designed: the three nvidia-pinned runs errored 24/24 in setup with the 451 reason, and no test ran on another provider.

### Runs (`LIVE_LLM_PROVIDER=qwen`, `--tb=long -rA`, logs `data/tmp/live_runs_<id>.log`)

| Run id | Result |
|---|---|
| qw_run1 | 24 passed (154 s) |
| qw_run2 | 24 passed (130 s) |
| qw_run3 | 24 passed (151 s) |
| qw_q04x10 (Q04 only ×10) | 10/10 passed |

Q04 / Q20 / M1-T1 took an identical tool path in every run: `search_with_filters` (count 47/33, `too_many=true`), then `get_options`, then `finish(clarify, too_many)`. There were zero `get_products_forbidden` events, no step-cap exhaustion, and no transport warnings or SDK retries. Q04 pinned: 13/13 (3 full runs + 10 isolated).

### Q04 root cause

**Did not reproduce** with a pinned provider (0/13). Evidence about the earlier run 2 failure:

- The earlier runs were unpinned (probe order nvidia → gemini → qwen → openai, chosen once per run). nvidia now returns 451 and gemini 404, so those runs silently fell through to qwen. Earlier runs 4–5 were confirmed as qwen: Q04 usage is byte-identical to the pinned qwen runs (33 209 input / 126 output tokens).
- Run 2's trace and assertion were lost, and it took 314 s against about 130–150 s for every qwen run. That fits either a provider change for that run (nvidia was still reachable in the first S2 pass) or transport retries; the qwen model path itself is deterministic. Classification: **(a) provider-side, most likely; unproven.** No sign of (b) model control-flow or (c) harness/stub bugs.

### Observations for @Coder / @Planner (not blockers)

1. `llm.client` retries on 403/451 (`PermissionDeniedError` / `APIStatusError` logged as "transport error"). These are not transient, so the retries only add latency.
2. `config/llm/providers.yaml` gemini `default_model: gemini-2.0-flash` returns 404, so the model id is stale.
3. Task configs default to `provider: openai` (e.g. `config/llm/search.yaml`), which is geo-blocked on this host. The app/S3 runtime needs a working provider choice.
4. Running with `-p no:cacheprovider` produces a `PytestConfigWarning: Unknown config option: cache_dir`. This is harmless; just don't pass that flag.

### Verdict

**TEST_PASS.** Offline is green (450 passed). Live pack 3/3 full runs at 24/24 on pinned qwen/qwen-plus, and Q04 passed 13/13. The earlier Q04 failure did not reproduce and is attributed to an unpinned provider/transport event. Caveat: the verdict provider is qwen, not the user's openai/nvidia preference (both region-blocked here).
