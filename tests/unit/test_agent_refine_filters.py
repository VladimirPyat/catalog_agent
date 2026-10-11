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
    rt = make_runtime(classify=FakeLLMClient(turns=[classify_turn("ok", "cpu")]), search=search, traces_dir=traces)
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("только до 15000", _refine_session(), rt)
    first_user = search.calls[0]["messages"][1]
    assert first_user["role"] == "user"
    assert first_user["content"] == f"{CURRENT_BLOCK}\nUser message:\nтолько до 15000"
    assert reply.status == "results"
    assert reply.applied == merged


def test_dual_refine_removal_drops_key(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No code-side merge: when the model drops a key («любой бренд»), `applied` follows the tool result."""
    new_applied = {"price": {"$lte": 15000}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 3, new_applied))
    stub.queue("get_products", products_found("cpu", [1, 2, 3], new_applied))
    search = FakeLLMClient(turns=[_search_then_results("cpu", new_applied)])
    rt = make_runtime(classify=FakeLLMClient(turns=[classify_turn("ok", "cpu")]), search=search, traces_dir=traces)
    session = _refine_session()
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("любой бренд, до 15000", session, rt)
    assert any(CURRENT_BLOCK in t for t in _user_texts(search))
    assert reply.applied == new_applied
    assert "brand" not in session.applied


def test_dual_category_switch_does_not_leak_filters(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Classifier switches cpu → gpu: search request has no `Current filters` block."""
    gpu_applied = {"brand": {"$eq": "AMD"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("gpu", 2, gpu_applied))
    stub.queue("get_products", products_found("gpu", [7, 8], gpu_applied))
    search = FakeLLMClient(turns=[_search_then_results("gpu", gpu_applied)])
    rt = make_runtime(classify=FakeLLMClient(turns=[classify_turn("ok", "gpu")]), search=search, traces_dir=traces)
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("видеокарта AMD", _refine_session(), rt)
    texts = _user_texts(search)
    assert texts
    assert not any("Current filters" in t for t in texts)
    assert reply.category == "gpu"
    assert reply.applied == gpu_applied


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
    single = FakeLLMClient(turns=[_finish_classify("cpu"), _search_then_results("cpu", merged)])
    rt = make_runtime(
        classify=FakeLLMClient(turns=[]),
        search=FakeLLMClient(turns=[]),
        single=single,
        mode="single",
        traces_dir=traces,
    )
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("только до 15000", _refine_session(), rt)
    search_msgs = [t for t in _user_texts(single) if t.startswith("Category locked")]
    assert search_msgs
    assert f"{CURRENT_BLOCK}\nUser message:\nтолько до 15000" in search_msgs[-1]
    assert reply.status == "results"
    assert reply.applied == merged


def test_single_category_switch_does_not_leak_filters(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Single mode, cpu → gpu: no `Current filters` block reaches the model."""
    gpu_applied = {"brand": {"$eq": "AMD"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("gpu", 2, gpu_applied))
    stub.queue("get_products", products_found("gpu", [7, 8], gpu_applied))
    single = FakeLLMClient(turns=[_finish_classify("gpu"), _search_then_results("gpu", gpu_applied)])
    rt = make_runtime(
        classify=FakeLLMClient(turns=[]),
        search=FakeLLMClient(turns=[]),
        single=single,
        mode="single",
        traces_dir=traces,
    )
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("видеокарта AMD", _refine_session(), rt)
    assert not any("Current filters" in t for t in _user_texts(single))
    assert reply.category == "gpu"
