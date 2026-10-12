"""[S2-ORCH] Small offline FakeLLM cases only (gate/policy edges). Pack = live + stubbed counts."""

from __future__ import annotations

import json
from pathlib import Path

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

from agent.config import AgentConfig
from agent.models import SessionState
from agent.orchestrator import annotate_search_thresholds, handle_turn
from llm.client import ToolCall
from llm.fake import FakeLLMClient, ScriptedTurn


@pytest.fixture
def traces(tmp_path: Path) -> Path:
    d = tmp_path / "traces"
    d.mkdir()
    return d


@pytest.mark.parametrize(
    ("count", "too_many", "within_limit"),
    [
        (0, False, False),
        (1, False, True),
        (10, False, True),
        (11, True, False),
        (47, True, False),
    ],
)
def test_annotate_search_thresholds(count: int, too_many: bool, within_limit: bool) -> None:
    """[S2-ORCH/BUG-001] Code compares max_results; LLM must use boolean flags."""
    status = "empty" if count == 0 else "found"
    out = annotate_search_thresholds(
        {"status": status, "category": "cpu", "applied": {}, "count": count, "errors": []},
        max_results=10,
    )
    assert out["too_many"] is too_many
    assert out["within_limit"] is within_limit


def test_get_products_forbidden_on_too_many(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[S2-ORCH/BUG-001] Hard-gate: LLM GP on first too_many must not reach catalog."""
    applied = {"brand": {"$eq": "Intel"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 47, applied))
    stub.queue("get_options", options_ok("cpu", applied))
    classify = FakeLLMClient(turns=[classify_turn("ok", "cpu")])
    search = FakeLLMClient(
        turns=[
            tool_turn(
                ("search_with_filters", {"category": "cpu", "filters": applied}),
                ("get_products", {"category": "cpu", "filters": applied, "limit": 20}),
            ),
            tool_turn(("finish", finish_args(outcome="clarify", clarify_reason="too_many"))),
        ]
    )
    cfg = AgentConfig(mode="dual", max_results=10, max_ids=20, step_cap=6, json_retries=2)
    rt = make_runtime(classify=classify, search=search, traces_dir=traces, config=cfg)
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("процессор Intel", None, rt)
    assert reply.status == "clarify"
    assert reply.reason == "too_many"
    assert "get_products" not in stub.names()


def test_refine_without_sf_reclassifies(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[S2-ORCH/BUG-001/Q09/fix_007] Seeded cpu+clarify_used; cpu refine finds no filters → classify gpu → search."""
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("gpu", 7, {"brand": {"$eq": "Palit"}}))
    stub.queue("get_products", products_found("gpu", [1, 2, 3, 4, 5, 6, 7], {"brand": {"$eq": "Palit"}}))
    classify = FakeLLMClient(turns=[classify_turn("ok", "gpu")])
    search = FakeLLMClient(
        turns=[
            # Refine in cpu: no search_with_filters → zero filters → reset + re-classify.
            tool_turn(("finish", finish_args(outcome="results"))),
            tool_turn(
                ("search_with_filters", {"category": "gpu", "filters": {"brand": {"$eq": "Palit"}}}),
                ("get_products", {"category": "gpu", "filters": {"brand": {"$eq": "Palit"}}, "limit": 20}),
                ("finish", finish_args(outcome="results")),
            ),
        ]
    )
    cfg = AgentConfig(mode="dual", max_results=10, max_ids=20, step_cap=6, json_retries=2)
    rt = make_runtime(classify=classify, search=search, traces_dir=traces, config=cfg)
    session = SessionState(
        phase="search",
        category="cpu",
        clarify_used=True,
        applied={"brand": {"$eq": "Intel"}},
        count=47,
    )
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("видюха 5070 от Palit", session, rt)
    assert reply.status == "results"
    assert reply.category == "gpu"
    assert reply.count == 7
    assert len(classify.calls) == 1
    assert "Follow-up after searching category `cpu`" in classify.calls[0]["messages"][1]["content"]
    assert search.calls[0]["messages"][1]["content"].startswith("Current filters:")


def test_category_switch_resets_too_many_budget(
    traces: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[S3-TICKET/category-switch/fix_007] cpu+clarify_used → zero cpu filters → motherboard too_many again."""
    applied_mb = {"socket": {"$eq": "AM4"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("motherboard", 47, applied_mb))
    stub.queue("get_options", options_ok("motherboard", applied_mb))
    classify = FakeLLMClient(turns=[classify_turn("ok", "motherboard")])
    search = FakeLLMClient(
        turns=[
            tool_turn(("finish", finish_args(outcome="results"))),
            tool_turn(
                ("search_with_filters", {"category": "motherboard", "filters": applied_mb}),
                ("finish", finish_args(outcome="clarify", clarify_reason="too_many")),
            ),
        ]
    )
    cfg = AgentConfig(mode="dual", max_results=10, max_ids=20, step_cap=6, json_retries=2)
    rt = make_runtime(classify=classify, search=search, traces_dir=traces, config=cfg)
    session = SessionState(
        phase="search",
        category="cpu",
        clarify_used=True,
        applied={"brand": {"$eq": "Intel"}},
        count=47,
    )
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("материнка AM4", session, rt)
    assert reply.status == "clarify"
    assert reply.reason == "too_many"
    assert reply.category == "motherboard"
    assert reply.count == 47
    assert reply.products == []
    assert session.clarify_used is True  # fresh too_many on the new category
    assert len(classify.calls) == 1
    assert len(search.calls) == 2
    assert not any(
        "Current filters" in str(m.get("content"))
        for m in search.calls[1]["messages"]
        if m.get("role") == "user"
    )
    assert "brand" not in reply.applied


def test_same_category_refine_keeps_too_many_budget(
    traces: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[S3-TICKET/category-switch/fix_007] Same-category refine after too_many force-delivers, no classifier call."""
    applied = {"brand": {"$eq": "Intel"}, "price": {"$lte": 20000}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("cpu", 18, applied))
    stub.queue("get_products", products_found("cpu", list(range(1, 19)), applied))
    classify = FakeLLMClient(turns=[])
    search = FakeLLMClient(
        turns=[
            tool_turn(
                ("search_with_filters", {"category": "cpu", "filters": applied}),
                ("get_products", {"category": "cpu", "filters": applied, "limit": 20}),
                ("finish", finish_args(outcome="results")),
            ),
        ]
    )
    cfg = AgentConfig(mode="dual", max_results=10, max_ids=20, step_cap=6, json_retries=2)
    rt = make_runtime(classify=classify, search=search, traces_dir=traces, config=cfg)
    session = SessionState(
        phase="search",
        category="cpu",
        clarify_used=True,
        applied={"brand": {"$eq": "Intel"}},
        count=47,
    )
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("только Core i5 и до 20000", session, rt)
    assert reply.status == "results"
    assert reply.category == "cpu"
    assert reply.count == 18
    assert len(reply.products) == 18
    assert classify.calls == []


def test_q13_step_cap_too_many(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[S2-ORCH/Q13] Offline: count=25, no finish until step_cap → clarify/too_many."""
    applied = {"brand": {"$eq": "AMD"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("gpu", 25, applied))
    stub.queue("get_options", options_ok("gpu", applied))
    classify = FakeLLMClient(turns=[classify_turn("ok", "gpu")])
    search = FakeLLMClient(
        turns=[
            tool_turn(("search_with_filters", {"category": "gpu", "filters": applied})),
            *[ScriptedTurn(content="still working") for _ in range(5)],
        ]
    )
    cfg = AgentConfig(mode="dual", max_results=10, max_ids=20, step_cap=6, json_retries=2)
    rt = make_runtime(classify=classify, search=search, traces_dir=traces, config=cfg)
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("видеокарта", None, rt)
    assert reply.status == "clarify"
    assert reply.reason == "too_many"
    assert reply.count == 25
    assert reply.products == []


def test_q14_error_on_bad_json(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[S2-ORCH/Q14] Offline: classifier JSON never valid → error."""
    classify = FakeLLMClient(
        turns=[
            ScriptedTurn(content="not-json"),
            ScriptedTurn(content="still bad"),
            ScriptedTurn(content="{"),
        ]
    )
    search = FakeLLMClient(turns=[])
    cfg = AgentConfig(mode="dual", max_results=10, max_ids=20, step_cap=6, json_retries=2)
    rt = make_runtime(classify=classify, search=search, traces_dir=traces, config=cfg)
    with stub_run_tool(monkeypatch, StubCatalog()):
        reply = handle_turn("процессор Intel", None, rt)
    assert reply.status == "error"
    assert reply.products == []


def test_products_never_invented(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[S2-ORCH] Products only from stub GP ids, never from LLM prose."""
    applied = {"brand": {"$eq": "AMD"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("gpu", 2, applied))
    stub.queue("get_products", products_found("gpu", [7, 8], applied))
    classify = FakeLLMClient(turns=[classify_turn("ok", "gpu")])
    search = FakeLLMClient(
        turns=[
            ScriptedTurn(
                content='I found products [{"id": 99999}]',
                tool_calls=[
                    ToolCall(
                        id="1",
                        name="search_with_filters",
                        arguments=json.dumps({"category": "gpu", "filters": applied}),
                    ),
                    ToolCall(
                        id="2",
                        name="get_products",
                        arguments=json.dumps({"category": "gpu", "filters": applied, "limit": 20}),
                    ),
                    ToolCall(id="3", name="finish", arguments=json.dumps(finish_args(outcome="results"))),
                ],
            )
        ]
    )
    rt = make_runtime(classify=classify, search=search, traces_dir=traces)
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("видеокарта", None, rt)
    assert reply.status == "results"
    assert reply.products == [{"id": 7}, {"id": 8}]


def test_single_mode_smoke(traces: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[S2-ORCH] Offline single-mode smoke with FakeLLM."""
    applied = {"brand": {"$eq": "AMD"}}
    stub = StubCatalog()
    stub.queue("search_with_filters", search_found("gpu", 2, applied))
    stub.queue("get_products", products_found("gpu", [9, 10], applied))
    single = FakeLLMClient(
        turns=[
            ScriptedTurn(
                content=None,
                tool_calls=[
                    ToolCall(
                        id="c",
                        name="finish_classify",
                        arguments=json.dumps({"disposition": "ok", "category": "gpu"}),
                    )
                ],
            ),
            tool_turn(
                ("search_with_filters", {"category": "gpu", "filters": applied}),
                ("get_products", {"category": "gpu", "filters": applied, "limit": 20}),
                ("finish", finish_args(outcome="results")),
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
    with stub_run_tool(monkeypatch, stub):
        reply = handle_turn("видеокарта RTX 5070", None, rt)
    assert reply.status == "results"
    assert reply.count == 2
    assert reply.products == [{"id": 9}, {"id": 10}]
