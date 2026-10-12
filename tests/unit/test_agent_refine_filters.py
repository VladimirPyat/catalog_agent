"""[S4-TICKET/refine-current-filters] Search model sees the previous turn's `applied` on refine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from tests.unit.agent_testlib import (
    StubCatalog,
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

TURN1_APPLIED: dict[str, Any] = {"brand": {"$eq": "Intel"}}
CURRENT_BLOCK = "Current filters: " + json.dumps(TURN1_APPLIED, ensure_ascii=False)


@pytest.fixture
def traces(tmp_path: Path) -> Path:
    d = tmp_path / "traces"
    d.mkdir()
    return d


def _user_texts(client: FakeLLMClient) -> list[str]:
    return [
        str(m.get("content") or "")
        for call in client.calls
        for m in call["messages"]
        if m.get("role") == "user"
    ]


def _refine_session(category: str = "cpu") -> SessionState:
    return SessionState(phase="search", category=category, applied=dict(TURN1_APPLIED), count=47)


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


def _has_block(messages: list[dict[str, Any]]) -> bool:
    """System prompts mention `Current filters` as an instruction; only user messages carry the block."""
    return any("Current filters: {" in str(m.get("content")) for m in messages if m.get("role") == "user")


def _finish_only() -> ScriptedTurn:
    return tool_turn(("finish", finish_args(outcome="results")))


def _tool_names(call: dict[str, Any]) -> list[str]:
    return [str((t.get("function") or t).get("name")) for t in call.get("tools") or []]


def _search_then_results(category: str, applied: dict[str, Any]) -> ScriptedTurn:
    return tool_turn(
        ("search_with_filters", {"category": category, "filters": applied}),
        ("get_products", {"category": category, "filters": applied, "limit": 20}),
        ("finish", finish_args(outcome="results")),
    )


def test_dual_refine_passes_current_filters(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn 2 (same category): the search request carries turn-1 `applied` before the new phrase."""
    merged = {**TURN1_APPLIED, "price": {"$lte": 15000}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 3, merged))
    stub.queue("get_products", products_found("cpu", [1, 2, 3], merged))
    search = FakeLLMClient(turns=[_search_then_results("cpu", merged)])
    classify = FakeLLMClient(turns=[])
    rt = make_runtime(classify=classify, search=search, traces_dir=traces)
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("только до 15000", _refine_session(), rt)
    first_user = search.calls[0]["messages"][1]
    assert first_user["role"] == "user"
    assert first_user["content"] == f"{CURRENT_BLOCK}\nUser message:\nтолько до 15000"
    assert reply.status == "results"
    assert reply.applied == merged
    assert classify.calls == []


def test_dual_refine_removal_drops_key(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No code-side merge: when the model drops a key («любой бренд»), `applied` follows the tool result."""
    new_applied = {"price": {"$lte": 15000}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 3, new_applied))
    stub.queue("get_products", products_found("cpu", [1, 2, 3], new_applied))
    search = FakeLLMClient(turns=[_search_then_results("cpu", new_applied)])
    classify = FakeLLMClient(turns=[])
    rt = make_runtime(classify=classify, search=search, traces_dir=traces)
    session = _refine_session()
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("любой бренд, до 15000", session, rt)
    assert any(CURRENT_BLOCK in t for t in _user_texts(search))
    assert reply.applied == new_applied
    assert "brand" not in session.applied
    assert classify.calls == []


def test_dual_category_switch_does_not_leak_filters(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """fix_007: cpu refine yields zero filters → reset → classifier gpu; gpu search has no `Current filters` block."""
    gpu_applied = {"brand": {"$eq": "AMD"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("gpu", 2, gpu_applied))
    stub.queue("get_products", products_found("gpu", [7, 8], gpu_applied))
    search = FakeLLMClient(turns=[_finish_only(), _search_then_results("gpu", gpu_applied)])
    classify = FakeLLMClient(turns=[classify_turn("ok", "gpu")])
    rt = make_runtime(classify=classify, search=search, traces_dir=traces)
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("видеокарта AMD", _refine_session(), rt)
    assert len(search.calls) == 2
    assert _has_block(search.calls[0]["messages"])
    assert not _has_block(search.calls[1]["messages"])
    assert reply.category == "gpu"
    assert reply.applied == gpu_applied
    assert len(classify.calls) == 1


def test_dual_first_turn_has_no_current_filters(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fresh session: the search user message is the raw text."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 2, TURN1_APPLIED))
    stub.queue("get_products", products_found("cpu", [1, 2], TURN1_APPLIED))
    search = FakeLLMClient(turns=[_search_then_results("cpu", TURN1_APPLIED)])
    rt = make_runtime(classify=FakeLLMClient(turns=[classify_turn("ok", "cpu")]), search=search, traces_dir=traces)
    with stub_run_tool(monkeypatch, stub):
        handle_turn("процессор Intel", None, rt)
    assert search.calls[0]["messages"][1]["content"] == "процессор Intel"


def test_single_refine_passes_current_filters(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Single mode, same category: the search step's user message carries turn-1 `applied`."""
    merged = {**TURN1_APPLIED, "price": {"$lte": 15000}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 3, merged))
    stub.queue("get_products", products_found("cpu", [1, 2, 3], merged))
    single = FakeLLMClient(turns=[_search_then_results("cpu", merged)])
    rt = make_runtime(
        classify=FakeLLMClient(turns=[]),
        search=FakeLLMClient(turns=[]),
        single=single,
        mode="single",
        traces_dir=traces,
    )
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("только до 15000", _refine_session(), rt)
    assert "finish_classify" not in _tool_names(single.calls[0])
    search_msgs = [t for t in _user_texts(single) if t.startswith("Category locked")]
    assert search_msgs
    assert f"{CURRENT_BLOCK}\nUser message:\nтолько до 15000" in search_msgs[-1]
    assert reply.status == "results"
    assert reply.applied == merged


def test_single_category_switch_does_not_leak_filters(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Single mode, fix_007: cpu refine yields zero filters → finish_classify gpu; the gpu search has no block."""
    gpu_applied = {"brand": {"$eq": "AMD"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("gpu", 2, gpu_applied))
    stub.queue("get_products", products_found("gpu", [7, 8], gpu_applied))
    single = FakeLLMClient(turns=[_finish_only(), _finish_classify("gpu"), _search_then_results("gpu", gpu_applied)])
    rt = make_runtime(
        classify=FakeLLMClient(turns=[]),
        search=FakeLLMClient(turns=[]),
        single=single,
        mode="single",
        traces_dir=traces,
    )
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("видеокарта AMD", _refine_session(), rt)
    assert len(single.calls) == 3
    assert _has_block(single.calls[0]["messages"])
    assert not _has_block(single.calls[-1]["messages"])
    assert reply.category == "gpu"
    assert reply.applied == gpu_applied




def test_dual_refine_reset_reclassify_drops_current_filters(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Refine loop ends without `search_with_filters` → state reset + re-classify: the new search has no block."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 2, TURN1_APPLIED))
    stub.queue("get_products", products_found("cpu", [1, 2], TURN1_APPLIED))
    search = FakeLLMClient(turns=[_finish_only(), _search_then_results("cpu", TURN1_APPLIED)])
    classify = FakeLLMClient(turns=[classify_turn("ok", "cpu")])
    rt = make_runtime(classify=classify, search=search, traces_dir=traces)
    with stub_run_tool(monkeypatch, stub):
        handle_turn("а что есть ещё", _refine_session(), rt)
    assert len(classify.calls) == 1
    assert len(search.calls) == 2
    assert search.calls[0]["messages"][1]["content"].startswith(CURRENT_BLOCK)
    assert search.calls[1]["messages"] is not search.calls[0]["messages"]
    assert search.calls[1]["messages"][1]["content"] == "а что есть ещё"
    assert not _has_block(search.calls[1]["messages"])


def test_dual_refine_without_applied_has_no_block(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Same category but empty `applied` (e.g. previous turn ended before any filter): raw text."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 2, TURN1_APPLIED))
    stub.queue("get_products", products_found("cpu", [1, 2], TURN1_APPLIED))
    search = FakeLLMClient(turns=[_search_then_results("cpu", TURN1_APPLIED)])
    classify = FakeLLMClient(turns=[])
    rt = make_runtime(classify=classify, search=search, traces_dir=traces)
    session = SessionState(phase="search", category="cpu", applied={}, count=None)
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("процессор Intel", session, rt)
    assert search.calls[0]["messages"][1]["content"] == "процессор Intel"
    assert classify.calls == []
    assert reply.status == "results"
    assert reply.category == "cpu"


def test_dual_refine_zero_filters_out_of_scope_keeps_prior_category(
    traces: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """fix_007 (replaces out_of_scope_kept_category_passes_block): zero-filter refine → reset → classifier
    out_of_scope is normalised to the prior `cpu` → fresh cpu search without block, fresh too_many budget."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 47, TURN1_APPLIED))
    stub.queue("get_options", options_ok("cpu", TURN1_APPLIED))
    search = FakeLLMClient(
        turns=[
            _finish_only(),
            tool_turn(
                ("search_with_filters", {"category": "cpu", "filters": TURN1_APPLIED}),
                ("finish", finish_args(outcome="clarify", clarify_reason="too_many")),
            ),
        ]
    )
    classify = FakeLLMClient(turns=[classify_turn("out_of_scope", None)])
    rt = make_runtime(classify=classify, search=search, traces_dir=traces)
    session = _refine_session()
    session.clarify_used = True
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("а что ещё посоветуешь", session, rt)
    assert len(classify.calls) == 1
    assert "Follow-up after searching category `cpu`" in classify.calls[0]["messages"][1]["content"]
    assert len(search.calls) == 2
    assert _has_block(search.calls[0]["messages"])
    assert not _has_block(search.calls[1]["messages"])
    assert reply.category == "cpu"
    assert reply.status == "clarify"
    assert reply.reason == "too_many"
    assert session.clarify_used is True


def test_single_first_turn_has_no_current_filters(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 2, TURN1_APPLIED))
    stub.queue("get_products", products_found("cpu", [1, 2], TURN1_APPLIED))
    single = FakeLLMClient(turns=[_finish_classify("cpu"), _search_then_results("cpu", TURN1_APPLIED)])
    rt = make_runtime(
        classify=FakeLLMClient(turns=[]),
        search=FakeLLMClient(turns=[]),
        single=single,
        mode="single",
        traces_dir=traces,
    )
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("процессор Intel", None, rt)
    texts = _user_texts(single)
    assert any(t.startswith("Category locked") for t in texts)
    assert not any("Current filters" in t for t in texts)
    assert reply.status == "results"


def test_single_refine_reset_reclassify_drops_current_filters(
    traces: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Single refine loop without `search_with_filters` → reset: the follow-up search request has no block."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 2, TURN1_APPLIED))
    stub.queue("get_products", products_found("cpu", [1, 2], TURN1_APPLIED))
    single = FakeLLMClient(
        turns=[
            _finish_only(),
            _finish_classify("cpu"),
            _search_then_results("cpu", TURN1_APPLIED),
        ]
    )
    rt = make_runtime(
        classify=FakeLLMClient(turns=[]),
        search=FakeLLMClient(turns=[]),
        single=single,
        mode="single",
        traces_dir=traces,
    )
    with stub_run_tool(monkeypatch, stub):
        handle_turn("а что есть ещё", _refine_session(), rt)
    assert len(single.calls) == 3
    refine_msgs = single.calls[0]["messages"]
    assert _has_block(refine_msgs)
    last = single.calls[-1]["messages"]
    assert last is not refine_msgs
    assert not _has_block(last)
