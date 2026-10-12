"""[FIX007] Refine turn = search in the prior category, no classifier call; zero filters → reset + re-classify.

Contract: `agent_docs/contracts/agent_reply.md` § State «Refine:». Offline FakeLLM + StubCatalog.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from tests.unit.agent_testlib import (
    StubCatalog,
    assert_trace_written,
    classify_turn,
    finish_args,
    make_runtime,
    options_ok,
    products_found,
    search_found,
    stub_run_tool,
    tool_turn,
)

from agent.models import SessionState
from agent.orchestrator import handle_turn
from llm.client import ToolCall
from llm.fake import FakeLLMClient, ScriptedTurn

CPU_APPLIED: dict[str, Any] = {"brand": {"$eq": "Intel"}}
FOLLOW_UP_HINT = "Follow-up after searching category `cpu`"


@pytest.fixture
def traces(tmp_path: Path) -> Path:
    d = tmp_path / "traces"
    d.mkdir()
    return d


def _after_too_many_cpu() -> SessionState:
    """cpu refine seed: previous reply was clarify/too_many (budget spent)."""
    return SessionState(phase="search", category="cpu", applied=dict(CPU_APPLIED), clarify_used=True, count=47)


def _has_block(messages: list[dict[str, Any]]) -> bool:
    return any("Current filters: {" in str(m.get("content")) for m in messages if m.get("role") == "user")


def _tool_names(call: dict[str, Any]) -> list[str]:
    return [str((t.get("function") or t).get("name")) for t in call.get("tools") or []]


def _finish_only() -> ScriptedTurn:
    return tool_turn(("finish", finish_args(outcome="results")))


def _finish_classify(category: str) -> ScriptedTurn:
    return ScriptedTurn(
        content=None,
        tool_calls=[
            ToolCall(
                id="c",
                name="finish_classify",
                arguments=json.dumps({"disposition": "ok", "category": category}),
            )
        ],
    )


def _search_then_results(category: str, applied: dict[str, Any]) -> ScriptedTurn:
    return tool_turn(
        ("search_with_filters", {"category": category, "filters": applied}),
        ("get_products", {"category": category, "filters": applied, "limit": 20}),
        ("finish", finish_args(outcome="results")),
    )


def _search_then_clarify(category: str, applied: dict[str, Any]) -> ScriptedTurn:
    return tool_turn(
        ("search_with_filters", {"category": category, "filters": applied}),
        ("finish", finish_args(outcome="clarify", clarify_reason="too_many")),
    )


def _dual_runtime(classify: FakeLLMClient, search: FakeLLMClient, traces: Path) -> Any:
    return make_runtime(classify=classify, search=search, traces_dir=traces)


def _single_runtime(classify: FakeLLMClient, single: FakeLLMClient, traces: Path) -> Any:
    return make_runtime(
        classify=classify,
        search=FakeLLMClient(turns=[]),
        single=single,
        mode="single",
        traces_dir=traces,
    )


def test_fix007_dual_refine_no_classify(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX007-dual-refine-no-classify] Refine with filters: search in cpu with the block, classifier untouched."""
    merged = {**CPU_APPLIED, "price": {"$lte": 15000}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 18, merged))
    stub.queue("get_products", products_found("cpu", list(range(1, 19)), merged))
    classify = FakeLLMClient(turns=[])
    search = FakeLLMClient(turns=[_search_then_results("cpu", merged)])
    rt = _dual_runtime(classify, search, traces)
    session = _after_too_many_cpu()
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("до 15000", session, rt)
    assert reply.status == "results"
    assert reply.category == "cpu"
    assert reply.count == 18
    assert classify.calls == []
    assert search.calls[0]["messages"][1]["content"].startswith("Current filters:")
    trace = assert_trace_written(traces, reply.trace_id)
    assert trace["classifier"] is None
    assert session.clarify_used is True


def test_fix007_dual_zero_filters_reset(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX007-dual-zero-filters-reset] SF with applied == {} → reset (clarify_used=False) → one classifier call."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 47, {}), search_found("cpu", 47, {}))
    stub.queue("get_options", options_ok("cpu", {}))
    classify = FakeLLMClient(turns=[classify_turn("ok", "cpu")])
    search = FakeLLMClient(
        turns=[
            tool_turn(
                ("search_with_filters", {"category": "cpu", "filters": {}}),
                ("finish", finish_args(outcome="results")),
            ),
            _search_then_clarify("cpu", {}),
        ]
    )
    rt = _dual_runtime(classify, search, traces)
    session = _after_too_many_cpu()
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("покажи что-нибудь", session, rt)
    assert len(classify.calls) == 1
    assert FOLLOW_UP_HINT in classify.calls[0]["messages"][1]["content"]
    # Without the reset clarify_used=True would force-deliver 47 → results.
    assert reply.status == "clarify"
    assert reply.reason == "too_many"
    assert reply.category == "cpu"
    assert session.clarify_used is True
    assert len(search.calls) == 2
    assert _has_block(search.calls[0]["messages"])
    assert not _has_block(search.calls[1]["messages"])


def test_fix007_dual_switch_after_too_many(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX007-dual-switch-after-too-many] «а теперь материнку»: zero cpu filters → motherboard, fresh clarify."""
    applied_mb = {"brand": {"$eq": "AMD"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("motherboard", 47, applied_mb))
    stub.queue("get_options", options_ok("motherboard", applied_mb))
    classify = FakeLLMClient(turns=[classify_turn("ok", "motherboard")])
    search = FakeLLMClient(turns=[_finish_only(), _search_then_clarify("motherboard", applied_mb)])
    rt = _dual_runtime(classify, search, traces)
    session = _after_too_many_cpu()
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("а теперь материнку", session, rt)
    assert reply.status == "clarify"
    assert reply.reason == "too_many"
    assert reply.category == "motherboard"
    assert reply.applied == applied_mb
    assert reply.applied != CPU_APPLIED
    assert reply.products == []
    assert len(classify.calls) == 1
    assert session.clarify_used is True
    assert not _has_block(search.calls[1]["messages"])


def test_fix007_dual_switch_pin_known_risk(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX007-dual-switch-pin] KNOWN RISK (design pin, not desired UX): a switch phrase carrying a filter that
    is valid in the prior category stays in that category. «тогда материнку AM4 до 13000» in cpu → the search
    model applies cpu filters → applied != {} → no re-classify → clarify_used=True force-delivers CPUs.

    Code deliberately does not second-guess a refine that found filters; the live risk is measured by eval
    e043 / e044 / e054 (combined S4 re-run). If a later fix adds a guard, this pin must be rewritten.
    """
    applied_cpu = {"socket": {"$eq": "AM4"}, "price": {"$lte": 13000}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 9, applied_cpu))
    stub.queue("get_products", products_found("cpu", list(range(1, 10)), applied_cpu))
    classify = FakeLLMClient(turns=[])
    search = FakeLLMClient(turns=[_search_then_results("cpu", applied_cpu)])
    rt = _dual_runtime(classify, search, traces)
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("тогда материнку AM4 до 13000", _after_too_many_cpu(), rt)
    assert reply.status == "results"
    assert reply.category == "cpu"
    assert classify.calls == []


def test_fix007_single_refine_no_classify(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX007-single-refine-no-classify] Single: first call already offers search tools, no finish_classify."""
    merged = {**CPU_APPLIED, "price": {"$lte": 15000}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 18, merged))
    stub.queue("get_products", products_found("cpu", list(range(1, 19)), merged))
    classify = FakeLLMClient(turns=[])
    single = FakeLLMClient(turns=[_search_then_results("cpu", merged)])
    rt = _single_runtime(classify, single, traces)
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("до 15000", _after_too_many_cpu(), rt)
    assert reply.status == "results"
    assert reply.category == "cpu"
    names = _tool_names(single.calls[0])
    assert "finish_classify" not in names
    assert "search_with_filters" in names
    assert classify.calls == []
    assert len(single.calls) == 1
    assert _has_block(single.calls[0]["messages"])


def test_fix007_single_zero_filters_reset(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX007-single-zero-filters-reset] Single: no SF in cpu → finish_classify motherboard → fresh too_many."""
    applied_mb = {"brand": {"$eq": "AMD"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("motherboard", 47, applied_mb))
    stub.queue("get_options", options_ok("motherboard", applied_mb))
    classify = FakeLLMClient(turns=[])
    single = FakeLLMClient(
        turns=[_finish_only(), _finish_classify("motherboard"), _search_then_clarify("motherboard", applied_mb)]
    )
    rt = _single_runtime(classify, single, traces)
    session = _after_too_many_cpu()
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("а теперь материнку", session, rt)
    assert reply.status == "clarify"
    assert reply.reason == "too_many"
    assert reply.category == "motherboard"
    assert session.clarify_used is True
    assert len(single.calls) == 3
    assert "finish_classify" not in _tool_names(single.calls[0])
    assert _tool_names(single.calls[1]) == ["finish_classify"]
    assert not _has_block(single.calls[2]["messages"])
    assert classify.calls == []


def test_fix007_after_results_classifies(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX007-after-results-classifies] After delivered results the next query is classified again."""
    gpu_applied = {"brand": {"$eq": "AMD"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 3, CPU_APPLIED), search_found("gpu", 2, gpu_applied))
    stub.queue(
        "get_products",
        products_found("cpu", [1, 2, 3], CPU_APPLIED),
        products_found("gpu", [7, 8], gpu_applied),
    )
    classify = FakeLLMClient(turns=[classify_turn("ok", "cpu"), classify_turn("ok", "gpu")])
    search = FakeLLMClient(
        turns=[_search_then_results("cpu", CPU_APPLIED), _search_then_results("gpu", gpu_applied)]
    )
    rt = _dual_runtime(classify, search, traces)
    session = SessionState()
    with stub_run_tool(monkeypatch, stub):
        first = handle_turn("процессор Intel", session, rt)
        assert first.status == "results"
        second = handle_turn("видеокарта AMD", session, rt)
    assert len(classify.calls) == 2
    assert FOLLOW_UP_HINT not in classify.calls[1]["messages"][1]["content"]
    assert second.status == "results"
    assert second.category == "gpu"
    assert not _has_block(search.calls[1]["messages"])
