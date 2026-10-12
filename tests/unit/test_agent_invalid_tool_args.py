"""[S4-BUG/invalid-tool-args] Broken tool_call JSON must not poison history; 4xx is not retried."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import openai
import pytest
from tests.unit.agent_testlib import (
    StubCatalog,
    assert_trace_written,
    classify_turn,
    finish_args,
    make_runtime,
    products_found,
    search_found,
)

import catalog.tools as catalog_tools
from agent.orchestrator import handle_turn
from catalog.tools import ToolContext
from llm.client import OpenAICompatibleClient, ToolCall
from llm.fake import FakeLLMClient, ScriptedTurn

BROKEN = '{"category": "cpu", "filters": {"brand": {"$eq": "Int'
APPLIED: dict[str, Any] = {"brand": {"$eq": "Intel"}, "price": {"$lte": 15000}}
MB_MISSING_BRACE = (
    '{"category": "motherboard", "filters": {"platform": {"$eq": "Intel"}, "socket": {"$eq": "LGA1700"}, '
    '"memory_type": {"$eq": "DDR5"}, "price": {"$lte": 8000}}'
)
MB_APPLIED: dict[str, Any] = {
    "platform": {"$eq": "Intel"},
    "socket": {"$eq": "LGA1700"},
    "memory_type": {"$eq": "DDR5"},
    "price": {"$lte": 8000},
}


@pytest.fixture
def traces(tmp_path: Path) -> Path:
    d = tmp_path / "traces"
    d.mkdir()
    return d


def _install_stub(monkeypatch: pytest.MonkeyPatch, stub: StubCatalog) -> None:
    """Broken JSON goes to the real run_tool (it answers bad_json before any DB access)."""
    real = catalog_tools.run_tool

    def _run(name: Any, args: Any, ctx: ToolContext) -> dict[str, Any]:
        try:
            json.loads(args)
        except ValueError:
            return real(name, args, ctx)
        return stub(name, args, ctx)

    monkeypatch.setattr("agent.orchestrator.run_tool", _run)


def _call(id_: str, name: str, args: dict[str, Any] | str) -> ToolCall:
    raw = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
    return ToolCall(id=id_, name=name, arguments=raw)


def _assert_protocol(messages: list[dict[str, Any]]) -> None:
    """Every echoed tool_call has JSON-object arguments and a matching tool result."""
    answered = {m["tool_call_id"] for m in messages if m.get("role") == "tool"}
    for m in messages:
        for tc in m.get("tool_calls") or []:
            assert isinstance(json.loads(tc["function"]["arguments"]), dict)
            assert tc["id"] in answered, tc["id"]


def _echoed(messages: list[dict[str, Any]], tc_id: str) -> str:
    for m in messages:
        for tc in m.get("tool_calls") or []:
            if tc["id"] == tc_id:
                return str(tc["function"]["arguments"])
    raise AssertionError(f"tool_call {tc_id} not echoed")


def _tool_result(messages: list[dict[str, Any]], tc_id: str) -> dict[str, Any]:
    for m in messages:
        if m.get("role") == "tool" and m.get("tool_call_id") == tc_id:
            return dict(json.loads(m["content"]))
    raise AssertionError(f"no tool result for {tc_id}")


def test_dual_broken_args_echoed_as_empty_object(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Step 1 broken SF → history gets `{}` + bad_json result; step 2 valid → results; trace keeps raw."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 3, APPLIED))
    stub.queue("get_products", products_found("cpu", [1, 2, 3], APPLIED))
    search = FakeLLMClient(
        turns=[
            ScriptedTurn(tool_calls=[_call("bad", "search_with_filters", BROKEN)]),
            ScriptedTurn(
                tool_calls=[
                    _call("sf", "search_with_filters", {"category": "cpu", "filters": APPLIED}),
                    _call("gp", "get_products", {"category": "cpu", "filters": APPLIED, "limit": 20}),
                    _call("fin", "finish", finish_args(outcome="results")),
                ]
            ),
        ]
    )
    rt = make_runtime(classify=FakeLLMClient(turns=[classify_turn("ok", "cpu")]), search=search, traces_dir=traces)
    _install_stub(monkeypatch, stub)

    reply = handle_turn("Ryzen 5 до 15000", None, rt)

    assert reply.status == "results"
    assert reply.count == 3
    assert len(search.calls) == 2
    second = search.calls[1]["messages"]
    assert _echoed(second, "bad") == "{}"
    bad_result = _tool_result(second, "bad")
    assert bad_result["status"] == "invalid"
    assert bad_result["errors"][0]["reason"] == "bad_json"
    _assert_protocol(second)

    trace = assert_trace_written(traces, reply.trace_id)
    raw_args = [e["arguments"] for e in trace["tool_events"] if e["name"] == "search_with_filters"]
    assert BROKEN in raw_args


def test_non_object_args_echoed_as_empty_object(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Valid JSON that is not an object (e.g. a list) is also replaced by `{}` in history."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 3, APPLIED))
    stub.queue("get_products", products_found("cpu", [1, 2, 3], APPLIED))
    search = FakeLLMClient(
        turns=[
            ScriptedTurn(tool_calls=[_call("lst", "search_with_filters", '["cpu"]')]),
            ScriptedTurn(
                tool_calls=[
                    _call("sf", "search_with_filters", {"category": "cpu", "filters": APPLIED}),
                    _call("gp", "get_products", {"category": "cpu", "filters": APPLIED, "limit": 20}),
                    _call("fin", "finish", finish_args(outcome="results")),
                ]
            ),
        ]
    )
    rt = make_runtime(classify=FakeLLMClient(turns=[classify_turn("ok", "cpu")]), search=search, traces_dir=traces)

    def _run(name: Any, args: Any, ctx: ToolContext) -> dict[str, Any]:
        if args == '["cpu"]':
            return catalog_tools.run_tool(name, args, ctx)
        return stub(name, args, ctx)

    monkeypatch.setattr("agent.orchestrator.run_tool", _run)

    reply = handle_turn("Ryzen 5 до 15000", None, rt)

    assert reply.status == "results"
    second = search.calls[1]["messages"]
    assert _echoed(second, "lst") == "{}"
    assert _tool_result(second, "lst")["errors"][0]["reason"] == "bad_json"
    _assert_protocol(second)


def test_single_broken_finish_classify_then_search(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Single mode: broken finish_classify is sanitized; extra calls after a good one still get results."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 3, APPLIED))
    stub.queue("get_products", products_found("cpu", [1, 2, 3], APPLIED))
    single = FakeLLMClient(
        turns=[
            ScriptedTurn(tool_calls=[_call("c1", "finish_classify", '{"disposition": "ok", "category": "cp')]),
            ScriptedTurn(
                tool_calls=[
                    _call("c2", "finish_classify", {"disposition": "ok", "category": "cpu"}),
                    _call("c3", "finish_classify", '{"disposition": "o'),
                ]
            ),
            ScriptedTurn(
                tool_calls=[
                    _call("sf", "search_with_filters", {"category": "cpu", "filters": APPLIED}),
                    _call("gp", "get_products", {"category": "cpu", "filters": APPLIED, "limit": 20}),
                    _call("fin", "finish", finish_args(outcome="results")),
                ]
            ),
        ]
    )
    rt = make_runtime(
        classify=FakeLLMClient(turns=[]),
        search=FakeLLMClient(turns=[]),
        single=single,
        mode="single",
        traces_dir=traces,
    )
    _install_stub(monkeypatch, stub)

    reply = handle_turn("Ryzen 5 до 15000", None, rt)

    assert reply.status == "results"
    assert len(single.calls) == 3
    second = single.calls[1]["messages"]
    assert _echoed(second, "c1") == "{}"
    assert _tool_result(second, "c1")["status"] == "invalid"
    search_msgs = single.calls[2]["messages"]
    assert _echoed(search_msgs, "c3") == "{}"
    assert _tool_result(search_msgs, "c3")["status"] == "skipped"
    _assert_protocol(search_msgs)


def test_dual_missing_final_brace_is_repaired(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """qwen quirk: SF args lack the final `}` → tool gets repaired JSON, history echoes it, trace keeps raw."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("motherboard", 3, MB_APPLIED))
    stub.queue("get_products", products_found("motherboard", [1, 2, 3], MB_APPLIED))
    search = FakeLLMClient(
        turns=[
            ScriptedTurn(tool_calls=[_call("sf", "search_with_filters", MB_MISSING_BRACE)]),
            ScriptedTurn(
                tool_calls=[
                    _call("gp", "get_products", {"category": "motherboard", "filters": MB_APPLIED, "limit": 20}),
                    _call("fin", "finish", finish_args(outcome="results")),
                ]
            ),
        ]
    )
    rt = make_runtime(
        classify=FakeLLMClient(turns=[classify_turn("ok", "motherboard")]), search=search, traces_dir=traces
    )
    _install_stub(monkeypatch, stub)

    reply = handle_turn("материнка Intel LGA1700 DDR5 до 8000", None, rt)

    assert reply.status == "results"
    sf_args = json.loads(stub.calls[0][1])
    assert stub.calls[0][0] == "search_with_filters"
    assert sf_args == {"category": "motherboard", "filters": MB_APPLIED}
    second = search.calls[1]["messages"]
    assert _echoed(second, "sf") == MB_MISSING_BRACE + "}"
    assert _tool_result(second, "sf")["status"] == "found"
    _assert_protocol(second)

    trace = assert_trace_written(traces, reply.trace_id)
    sf_events = [e for e in trace["tool_events"] if e["name"] == "search_with_filters"]
    assert sf_events[0]["arguments"] == MB_MISSING_BRACE
    assert sf_events[0]["args_repaired"] is True
    gp_events = [e for e in trace["tool_events"] if e["name"] == "get_products"]
    assert "args_repaired" not in gp_events[0]


def test_single_finish_classify_missing_brace_is_repaired(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Single mode: finish_classify args missing the final `}` are repaired and accepted on the first step."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 3, APPLIED))
    stub.queue("get_products", products_found("cpu", [1, 2, 3], APPLIED))
    raw = '{"disposition": "ok", "category": "cpu"'
    single = FakeLLMClient(
        turns=[
            ScriptedTurn(tool_calls=[_call("c1", "finish_classify", raw)]),
            ScriptedTurn(
                tool_calls=[
                    _call("sf", "search_with_filters", {"category": "cpu", "filters": APPLIED}),
                    _call("gp", "get_products", {"category": "cpu", "filters": APPLIED, "limit": 20}),
                    _call("fin", "finish", finish_args(outcome="results")),
                ]
            ),
        ]
    )
    rt = make_runtime(
        classify=FakeLLMClient(turns=[]),
        search=FakeLLMClient(turns=[]),
        single=single,
        mode="single",
        traces_dir=traces,
    )
    _install_stub(monkeypatch, stub)

    reply = handle_turn("Ryzen 5 до 15000", None, rt)

    assert reply.status == "results"
    assert len(single.calls) == 2
    search_msgs = single.calls[1]["messages"]
    assert _echoed(search_msgs, "c1") == raw + "}"
    _assert_protocol(search_msgs)
    trace = assert_trace_written(traces, reply.trace_id)
    clf_event = next(e for e in trace["tool_events"] if e["name"] == "finish_classify")
    assert clf_event["arguments"] == raw
    assert clf_event["args_repaired"] is True


def _status_error(cls: type[openai.APIStatusError], status: int) -> openai.APIStatusError:
    request = httpx.Request("POST", "http://llm.test/v1/chat/completions")
    response = httpx.Response(status, request=request)
    return cls("boom", response=response, body=None)


class _RaisingCompletions:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc
        self.calls = 0

    def create(self, **_kwargs: Any) -> Any:
        self.calls += 1
        raise self.exc


def _client_with(monkeypatch: pytest.MonkeyPatch, exc: BaseException) -> tuple[OpenAICompatibleClient, Any]:
    monkeypatch.setattr("llm.client.time.sleep", lambda _s: None)
    client = OpenAICompatibleClient(api_key="test", base_url="http://llm.test/v1", model="m", retries=3)
    completions = _RaisingCompletions(exc)
    monkeypatch.setattr(client._client.chat, "completions", completions)
    return client, completions


@pytest.mark.parametrize(
    ("cls", "status"),
    [
        (openai.BadRequestError, 400),
        (openai.AuthenticationError, 401),
        (openai.NotFoundError, 404),
        (openai.UnprocessableEntityError, 422),
    ],
)
def test_client_does_not_retry_4xx(
    monkeypatch: pytest.MonkeyPatch, cls: type[openai.APIStatusError], status: int
) -> None:
    client, completions = _client_with(monkeypatch, _status_error(cls, status))
    with pytest.raises(cls):
        client.complete([{"role": "user", "content": "x"}])
    assert completions.calls == 1


@pytest.mark.parametrize(
    ("cls", "status"),
    [
        (openai.InternalServerError, 500),
        (openai.InternalServerError, 503),
        (openai.RateLimitError, 429),
        (openai.APIStatusError, 408),
        (openai.ConflictError, 409),
    ],
)
def test_client_retries_transient_status(
    monkeypatch: pytest.MonkeyPatch, cls: type[openai.APIStatusError], status: int
) -> None:
    client, completions = _client_with(monkeypatch, _status_error(cls, status))
    with pytest.raises(cls):
        client.complete([{"role": "user", "content": "x"}])
    assert completions.calls == 4


def test_client_retries_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
    exc = openai.APIConnectionError(request=httpx.Request("POST", "http://llm.test/v1/chat/completions"))
    client, completions = _client_with(monkeypatch, exc)
    with pytest.raises(openai.APIConnectionError):
        client.complete([{"role": "user", "content": "x"}])
    assert completions.calls == 4
