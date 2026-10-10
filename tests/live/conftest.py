"""Live S2: real provider clients + real taxonomy schemas; catalog counts stubbed in tests.

Loads known provider key env names from the project dotenv when readable, without printing values.

Provider selection:
- `LIVE_LLM_PROVIDER=<name>` pins one provider from `config/llm/providers.yaml`. If its probe fails,
  every live test fails with the probe error (type / HTTP status / error code) — no fallback.
- Unset: legacy probe order (first provider that answers). The chosen provider is still logged and
  recorded, but runs are not comparable across provider switches — pin for any verdict run.

Run artefacts (kept after the run, `data/tmp/` is gitignored):
- `data/tmp/live_runs/<LIVE_RUN_ID or timestamp>/provider.json` — provider + model (no keys).
- `.../traces/<test>/YYYYMMDD.jsonl` — JSONL traces of every turn of that test.
- `.../results.jsonl` — one line per test: outcome, duration, turn summaries, warnings/errors logged.
On failure the turn summaries and captured agent/llm/http log lines are attached to the report.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker
from tests.integration.catalog_testlib import imported_engine

from catalog.filters import refresh_filters
from catalog.tools import ToolContext
from core.settings import PROJECT_ROOT
from llm.client import LLMClient, OpenAICompatibleClient
from llm.config import load_providers, load_task_config

logger = logging.getLogger(__name__)

_KEY_ENVS = ("OPENAI_API_KEY", "NVIDIA_API_KEY", "GEMINI_API_KEY", "QWEN_API_KEY")
# Prefer non-OpenAI first: this host often gets OpenAI 403 unsupported_country_region_territory.
_PROVIDER_PROBE_ORDER = ("nvidia", "gemini", "qwen", "openai")
_PIN_ENV = "LIVE_LLM_PROVIDER"
_RUN_ID_ENV = "LIVE_RUN_ID"
_CAPTURED_LOGGERS = ("agent", "llm", "catalog", "openai", "httpx")

_TRACES_DIR_KEY = pytest.StashKey[Path]()
_LOG_LINES_KEY = pytest.StashKey[list[str]]()
_STARTED_KEY = pytest.StashKey[float]()
_SELECTED: dict[str, str | None] = {"provider": None, "model": None}


def _load_provider_keys_from_dotenv() -> None:
    """Populate os.environ for known key names only; never log values."""
    path = PROJECT_ROOT / ".env"
    try:
        readable = path.is_file() and os.access(path, os.R_OK)
    except OSError:
        return
    if not readable:
        return
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key not in _KEY_ENVS:
            continue
        value = value.strip().strip("'").strip('"')
        if value and not os.environ.get(key, "").strip():
            os.environ[key] = value


_load_provider_keys_from_dotenv()


def _any_key_present() -> bool:
    return any(os.environ.get(k, "").strip() for k in _KEY_ENVS)


def _run_dir() -> Path:
    run_id = os.environ.get(_RUN_ID_ENV, "").strip()
    if not run_id:
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        os.environ[_RUN_ID_ENV] = run_id
    d = PROJECT_ROOT / "data" / "tmp" / "live_runs" / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _describe_exc(exc: BaseException) -> str:
    """Error type / HTTP status / provider error code — never the request or headers."""
    parts = [type(exc).__name__]
    status = getattr(exc, "status_code", None)
    if status is not None:
        parts.append(f"status={status}")
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error", body)
        code = err.get("code") if isinstance(err, dict) else None
        if code:
            parts.append(f"code={code}")
    return " ".join(parts)


def _probe_client(provider_name: str) -> tuple[LLMClient | None, str, str]:
    """Return (client, model, error description). Client is None when the probe failed."""
    providers = load_providers()
    if provider_name not in providers:
        return None, "", f"unknown provider {provider_name!r} (known: {sorted(providers)})"
    p = providers[provider_name]
    model = p.default_model
    key = os.environ.get(p.api_key_env, "").strip()
    if not key:
        return None, model, f"{p.api_key_env} not set"
    task = load_task_config("classify")
    client = OpenAICompatibleClient(
        api_key=key,
        base_url=p.base_url,
        model=model,
        temperature=0.0,
        retries=1,
    )
    try:
        turn = client.complete(
            [
                {
                    "role": "user",
                    "content": 'Reply with JSON only: {"ok": true}',
                }
            ],
            response_format={"type": "json_object"},
        )
    except Exception as exc:  # noqa: BLE001 — probe reports the failure to the caller
        return None, model, _describe_exc(exc)
    if not (turn.content or turn.tool_calls):
        return None, model, "empty probe reply"
    # Rebuild with task retries for real suite
    return (
        OpenAICompatibleClient(
            api_key=key,
            base_url=p.base_url,
            model=model,
            temperature=task.temperature,
            retries=task.retries,
        ),
        model,
        "",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if _any_key_present():
        return
    skip = pytest.mark.skip(reason="no LLM provider API key in environment")
    for item in items:
        if item.get_closest_marker("live"):
            item.add_marker(skip)


@pytest.fixture(scope="session")
def live_run_dir() -> Path:
    return _run_dir()


@pytest.fixture(scope="session")
def live_llm_selection(live_run_dir: Path) -> dict[str, Any]:
    """Probe once per session. Pinned provider: no fallback; failure is recorded, not hidden."""
    pinned = os.environ.get(_PIN_ENV, "").strip()
    order = (pinned,) if pinned else _PROVIDER_PROBE_ORDER
    probes: list[dict[str, str]] = []
    chosen: dict[str, Any] = {"client": None, "provider": None, "model": None}
    for name in order:
        client, model, err = _probe_client(name)
        probes.append({"provider": name, "model": model, "error": err})
        if client is not None:
            chosen = {"client": client, "provider": name, "model": model}
            break
    record = {
        "pinned": pinned or None,
        "provider": chosen["provider"],
        "model": chosen["model"],
        "probes": probes,
    }
    (live_run_dir / "provider.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    msg = f"live LLM: pinned={pinned or '-'} provider={chosen['provider']} model={chosen['model']} probes={probes}"
    logger.warning(msg)
    print(f"\n[{msg}] run_dir={live_run_dir}")
    chosen["pinned"] = pinned or None
    chosen["probes"] = probes
    _SELECTED.update(provider=chosen["provider"], model=chosen["model"])
    return chosen


@pytest.fixture(scope="session")
def live_tool_ctx(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ToolContext]:
    """Real taxonomy from imported CSV/DB — used for tool schemas; counts come from stubs."""
    engine = imported_engine(Path(tmp_path_factory.mktemp("live_db")) / "catalog.db")
    with Session(engine) as s:
        tax = refresh_filters(s)
    ctx = ToolContext(sessionmaker(engine), tax)
    yield ctx
    engine.dispose()


@pytest.fixture(scope="session")
def live_llm_client(live_llm_selection: dict[str, Any]) -> LLMClient:
    client = live_llm_selection["client"]
    if client is None:
        if live_llm_selection["pinned"]:
            pytest.fail(
                f"pinned provider {live_llm_selection['pinned']!r} failed probe: "
                f"{live_llm_selection['probes']} (no fallback when {_PIN_ENV} is set)",
                pytrace=False,
            )
        pytest.skip(f"no working LLM provider (all probes failed): {live_llm_selection['probes']}")
    return client


def _test_slug(item: pytest.Item) -> str:
    short = re.sub(r"[^A-Za-z0-9_.-]+", "_", item.name)[:60].strip("_")
    digest = hashlib.sha1(item.nodeid.encode("utf-8")).hexdigest()[:8]
    return f"{short}_{digest}"


class _ListHandler(logging.Handler):
    def __init__(self, sink: list[str]) -> None:
        super().__init__(level=logging.INFO)
        self._sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        line = f"{record.levelname} {record.name}: {record.getMessage()}"
        if record.exc_info and record.exc_info[1] is not None:
            line += f" | exc={_describe_exc(record.exc_info[1])}"
        self._sink.append(line)


@pytest.fixture(autouse=True)
def _live_capture(request: pytest.FixtureRequest) -> Iterator[None]:
    """Collect agent/llm/http log lines for each live test (errors are swallowed into status=error)."""
    if request.node.get_closest_marker("live") is None:
        yield
        return
    lines: list[str] = []
    request.node.stash[_LOG_LINES_KEY] = lines
    request.node.stash[_STARTED_KEY] = time.perf_counter()
    handler = _ListHandler(lines)
    saved: list[tuple[logging.Logger, int]] = []
    for name in _CAPTURED_LOGGERS:
        lg = logging.getLogger(name)
        saved.append((lg, lg.level))
        lg.setLevel(logging.INFO)
        lg.addHandler(handler)
    try:
        yield
    finally:
        for lg, level in saved:
            lg.removeHandler(handler)
            lg.setLevel(level)


@pytest.fixture
def live_traces(request: pytest.FixtureRequest, live_run_dir: Path) -> Path:
    d = live_run_dir / "traces" / _test_slug(request.node)
    d.mkdir(parents=True, exist_ok=True)
    request.node.stash[_TRACES_DIR_KEY] = d
    return d


@pytest.fixture
def live_runtime(live_tool_ctx: ToolContext, live_traces: Path, live_llm_client: LLMClient):
    from agent.config import load_agent_config
    from agent.orchestrator import AgentRuntime

    cfg = load_agent_config()
    return AgentRuntime(
        tool_ctx=live_tool_ctx,
        config=cfg,
        classify_client=live_llm_client,
        search_client=live_llm_client,
        single_client=live_llm_client,
        traces_dir=live_traces,
    )


def _turn_summary(rec: dict[str, Any]) -> dict[str, Any]:
    events = []
    for ev in rec.get("tool_events") or []:
        res = ev.get("result") or {}
        brief = {
            k: res.get(k)
            for k in ("status", "count", "too_many", "within_limit", "error", "outcome", "clarify_reason", "reason")
            if isinstance(res, dict) and k in res
        }
        events.append({"name": ev.get("name"), "args": ev.get("arguments"), "result": brief})
    return {
        "trace_id": rec.get("trace_id"),
        "user_text": rec.get("user_text"),
        "status": rec.get("status"),
        "reason": rec.get("reason"),
        "classifier": rec.get("classifier"),
        "tool_events": events,
        "usage": rec.get("usage"),
        "total_latency_ms": rec.get("total_latency_ms"),
        "state_after": {
            k: (rec.get("state_after") or {}).get(k) for k in ("phase", "category", "count", "clarify_used", "applied")
        },
    }


def _read_turns(traces_dir: Path | None) -> list[dict[str, Any]]:
    if traces_dir is None or not traces_dir.is_dir():
        return []
    turns: list[dict[str, Any]] = []
    for path in sorted(traces_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                turns.append(_turn_summary(json.loads(line)))
    return turns


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" or item.get_closest_marker("live") is None:
        return
    traces_dir = item.stash.get(_TRACES_DIR_KEY, None)
    lines = item.stash.get(_LOG_LINES_KEY, [])
    started = item.stash.get(_STARTED_KEY, None)
    turns = _read_turns(traces_dir)
    notable = [ln for ln in lines if not (ln.startswith("INFO httpx") and " 200 " in ln)]
    row = {
        "nodeid": item.nodeid,
        "outcome": report.outcome,
        "duration_s": round(time.perf_counter() - started, 2) if started is not None else None,
        "provider": _SELECTED["provider"],
        "model": _SELECTED["model"],
        "turns": turns,
        "log": notable,
    }
    run_dir = _run_dir()
    with (run_dir / "results.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    if report.failed:
        body = json.dumps(
            {"traces_dir": str(traces_dir), "turns": turns, "log": notable},
            ensure_ascii=False,
            indent=2,
        )
        report.sections.append(("live turn trace", body))
