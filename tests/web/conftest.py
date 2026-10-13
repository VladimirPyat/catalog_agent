"""Fixtures for S3 web chat TestClient tests (FakeLLM, no provider keys)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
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

from api.chat_service import MemorySessionStore
from api.main import create_app
from api.quota import DailyRequestQuota
from api.web_config import WebConfig
from llm.fake import FakeLLMClient, ScriptedTurn


def facet_options(
    category: str,
    applied: dict[str, Any] | None = None,
    *,
    count: int = 47,
    include_price_range: bool = False,
    price_min: int = 12000,
    price_max: int = 89999,
) -> dict[str, Any]:
    """get_options-shaped facets for clarify buttons / hints / price hint."""
    options: list[dict[str, Any]] = [
        {
            "key": "brand",
            "label": "Бренд",
            "type": "enum",
            "unit": None,
            "values": [
                {"value": "Intel", "count": 10},
                {"value": "AMD", "count": 10},
            ],
            "range": None,
        }
    ]
    if include_price_range:
        options.append(
            {
                "key": "price",
                "label": "Цена",
                "type": "number",
                "unit": "₽",
                "values": [],
                "range": {"min": price_min, "max": price_max},
            }
        )
    return {
        "status": "ok",
        "category": category,
        "applied": applied if applied is not None else {},
        "count": count,
        "options": options,
        "errors": [],
    }


@pytest.fixture
def traces_dir(tmp_path: Path) -> Path:
    d = tmp_path / "traces"
    d.mkdir()
    return d


@pytest.fixture
def web_config() -> WebConfig:
    return WebConfig(
        session_ttl_seconds=7200,
        max_history_messages=50,
        show_trace_panel=True,
        host="127.0.0.1",
        port=8080,
        results_table_min_count=5,
        results_snapshot_ttl_seconds=7200,
        results_snapshot_max_entries=64,
        results_table_page_size=20,
    )


@pytest.fixture
def session_store(web_config: WebConfig) -> MemorySessionStore:
    return MemorySessionStore(
        ttl_seconds=web_config.session_ttl_seconds,
        max_history_messages=web_config.max_history_messages,
    )


@pytest.fixture
def stub_catalog(monkeypatch: pytest.MonkeyPatch) -> Iterator[StubCatalog]:
    stub = StubCatalog()
    with stub_run_tool(monkeypatch, stub):
        yield stub


def build_client(
    *,
    classify: FakeLLMClient,
    search: FakeLLMClient,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    results_store: Any | None = None,
    session_factory: Any | None = None,
    runtime: Any | None = None,
    quota: DailyRequestQuota | None = None,
    monkeypatch: pytest.MonkeyPatch | None = None,
    client: tuple[str, int] | None = None,
) -> TestClient:
    """Create TestClient with injected FakeLLM runtime (lifespan on enter).

    ``quota`` (needs ``monkeypatch``) replaces the quota that ``make_chat_service``
    builds, both eagerly and in the lifespan; ``client`` sets the peer address.
    """
    if quota is not None:
        assert monkeypatch is not None, "quota injection needs monkeypatch"
        monkeypatch.setattr("api.deps.make_quota", lambda *_a, **_k: quota)
    rt = runtime or make_runtime(
        classify=classify, search=search, traces_dir=traces_dir
    )
    app = create_app(
        runtime=rt,
        session_store=session_store,
        web_config=web_config,
        traces_dir=traces_dir,
        results_store=results_store,
        session_factory=session_factory,
    )
    if client is not None:
        return TestClient(app, client=client)
    return TestClient(app)


class QuotaClock:
    """Mutable aware-datetime holder (Europe/Moscow) used as the quota clock."""

    def __init__(self, now: datetime | None = None) -> None:
        self.now = now or datetime(2026, 10, 13, 12, 0, tzinfo=ZoneInfo("Europe/Moscow"))

    def __call__(self) -> datetime:
        return self.now


def make_quota(limit: int, clock: QuotaClock | None = None, *, salt: str = "test-salt") -> DailyRequestQuota:
    return DailyRequestQuota(
        limit=limit, salt=salt, timezone="Europe/Moscow", clock=clock or QuotaClock()
    )


def script_out_of_scope() -> tuple[FakeLLMClient, FakeLLMClient]:
    return FakeLLMClient(turns=[classify_turn("out_of_scope", None)]), FakeLLMClient(turns=[])


def script_category_unsupported() -> tuple[FakeLLMClient, FakeLLMClient]:
    return (
        FakeLLMClient(turns=[classify_turn("category_unsupported", None)]),
        FakeLLMClient(turns=[]),
    )


def script_multiclass() -> tuple[FakeLLMClient, FakeLLMClient]:
    return (
        FakeLLMClient(turns=[classify_turn("multiclass_unsupported", None)]),
        FakeLLMClient(turns=[]),
    )


def script_results(
    stub: StubCatalog,
    *,
    category: str = "gpu",
    ids: list[int] | None = None,
    applied: dict[str, Any] | None = None,
    count: int | None = None,
) -> tuple[FakeLLMClient, FakeLLMClient]:
    product_ids = ids if ids is not None else [1, 2]
    filters = applied if applied is not None else {"brand": {"$eq": "AMD"}}
    total = count if count is not None else len(product_ids)
    stub.queue("search_with_filters", search_found(category, total, filters))
    stub.queue(
        "get_products",
        products_found(category, product_ids, filters, count=total),
    )
    classify = FakeLLMClient(turns=[classify_turn("ok", category)])
    search = FakeLLMClient(
        turns=[
            tool_turn(
                ("search_with_filters", {"category": category, "filters": filters}),
                ("get_products", {"category": category, "filters": filters, "limit": 20}),
                ("finish", finish_args(outcome="results")),
            )
        ]
    )
    return classify, search


def script_clarify_empty(stub: StubCatalog) -> tuple[FakeLLMClient, FakeLLMClient]:
    applied = {"brand": {"$eq": "AMD"}}
    stub.queue("search_with_filters", search_found("gpu", 0, applied))
    classify = FakeLLMClient(turns=[classify_turn("ok", "gpu")])
    search = FakeLLMClient(
        turns=[
            tool_turn(
                ("search_with_filters", {"category": "gpu", "filters": applied}),
                ("finish", finish_args(outcome="clarify", clarify_reason="empty")),
            )
        ]
    )
    return classify, search


def script_clarify_too_many(
    stub: StubCatalog,
    *,
    include_price_range: bool = False,
) -> tuple[FakeLLMClient, FakeLLMClient]:
    applied = {"brand": {"$eq": "Intel"}}
    stub.queue("search_with_filters", search_found("cpu", 47, applied))
    stub.queue(
        "get_options",
        facet_options(
            "cpu",
            applied,
            count=47,
            include_price_range=include_price_range,
        ),
    )
    classify = FakeLLMClient(turns=[classify_turn("ok", "cpu")])
    search = FakeLLMClient(
        turns=[
            tool_turn(
                ("search_with_filters", {"category": "cpu", "filters": applied}),
                ("finish", finish_args(outcome="clarify", clarify_reason="too_many")),
            )
        ]
    )
    return classify, search


def script_clarify_then_results(
    stub: StubCatalog,
    *,
    ids: list[int] | None = None,
    count: int = 8,
) -> tuple[FakeLLMClient, FakeLLMClient]:
    """Turn 1: clarify/too_many; turn 2: results (facets must hide)."""
    product_ids = ids if ids is not None else [11, 12, 13, 14, 15]
    clarify_applied = {"brand": {"$eq": "Intel"}}
    results_applied = {"brand": {"$eq": "AMD"}}
    stub.queue("search_with_filters", search_found("cpu", 47, clarify_applied))
    stub.queue(
        "get_options",
        facet_options("cpu", clarify_applied, count=47),
    )
    stub.queue(
        "search_with_filters",
        search_found("cpu", count, results_applied),
    )
    stub.queue(
        "get_products",
        products_found("cpu", product_ids, results_applied, count=count),
    )
    # Dual path re-classifies every turn (category-switch reset).
    classify = FakeLLMClient(
        turns=[classify_turn("ok", "cpu"), classify_turn("ok", "cpu")]
    )
    search = FakeLLMClient(
        turns=[
            tool_turn(
                (
                    "search_with_filters",
                    {"category": "cpu", "filters": clarify_applied},
                ),
                (
                    "finish",
                    finish_args(outcome="clarify", clarify_reason="too_many"),
                ),
            ),
            tool_turn(
                (
                    "search_with_filters",
                    {"category": "cpu", "filters": results_applied},
                ),
                (
                    "get_products",
                    {
                        "category": "cpu",
                        "filters": results_applied,
                        "limit": 20,
                    },
                ),
                ("finish", finish_args(outcome="results")),
            ),
        ]
    )
    return classify, search


def script_search_turns(
    stub: StubCatalog,
    applied_per_turn: list[dict[str, Any]],
    *,
    category: str = "cpu",
    ids: list[int] | None = None,
) -> tuple[FakeLLMClient, FakeLLMClient]:
    """N same-category results turns; turn i's search returns ``applied_per_turn[i]``.

    Every turn is re-classified ``ok`` (dual mode), so turns 2+ are refine turns
    whose search call carries ``Current filters: {…}`` of the previous turn.
    """
    product_ids = ids if ids is not None else [1, 2]
    search_turns: list[ScriptedTurn] = []
    for applied in applied_per_turn:
        stub.queue(
            "search_with_filters",
            search_found(category, len(product_ids), applied),
        )
        stub.queue(
            "get_products",
            products_found(category, product_ids, applied, count=len(product_ids)),
        )
        search_turns.append(
            tool_turn(
                ("search_with_filters", {"category": category, "filters": applied}),
                (
                    "get_products",
                    {"category": category, "filters": applied, "limit": 20},
                ),
                ("finish", finish_args(outcome="results")),
            )
        )
    classify = FakeLLMClient(
        turns=[classify_turn("ok", category) for _ in applied_per_turn]
    )
    return classify, FakeLLMClient(turns=search_turns)


def script_clarify_then_refines(
    stub: StubCatalog,
    clarify_applied: dict[str, Any],
    refine_applied: list[dict[str, Any]],
    *,
    category: str = "cpu",
    ids: list[int] | None = None,
) -> tuple[FakeLLMClient, FakeLLMClient]:
    """Turn 1: clarify/too_many with ``clarify_applied`` (phase stays ``search``);
    each following turn: search returns ``refine_applied[i]`` and delivers results.

    Only turn 2 is a refine (``Current filters`` block); after a ``results`` turn
    the orchestrator returns to ``classify``, so turn 3+ start a fresh search.
    """
    product_ids = ids if ids is not None else [1, 2]
    stub.queue("search_with_filters", search_found(category, 47, clarify_applied))
    stub.queue("get_options", facet_options(category, clarify_applied, count=47))
    turns: list[ScriptedTurn] = [
        tool_turn(
            ("search_with_filters", {"category": category, "filters": clarify_applied}),
            ("finish", finish_args(outcome="clarify", clarify_reason="too_many")),
        )
    ]
    for applied in refine_applied:
        stub.queue(
            "search_with_filters",
            search_found(category, len(product_ids), applied),
        )
        stub.queue(
            "get_products",
            products_found(category, product_ids, applied, count=len(product_ids)),
        )
        turns.append(
            tool_turn(
                ("search_with_filters", {"category": category, "filters": applied}),
                (
                    "get_products",
                    {"category": category, "filters": applied, "limit": 20},
                ),
                ("finish", finish_args(outcome="results")),
            )
        )
    classify = FakeLLMClient(
        turns=[classify_turn("ok", category) for _ in range(1 + len(refine_applied))]
    )
    return classify, FakeLLMClient(turns=turns)


def script_clarify_streak(
    stub: StubCatalog,
    categories: list[str],
    *,
    count: int = 47,
    first_in_search: bool = False,
) -> tuple[FakeLLMClient, FakeLLMClient]:
    """N turns of clarify/too_many, one per category (a switch resets the agent state).

    After a clarify the session is in ``search``: the dual path first runs a refine
    search; a finish without ``search_with_filters`` makes it re-classify into the
    new category. ``first_in_search`` — the session is already in ``search`` before
    the first turn.
    """
    classify_turns: list[ScriptedTurn] = []
    search_turns: list[ScriptedTurn] = []
    for i, category in enumerate(categories):
        applied = {"brand": {"$eq": "Intel"}}
        stub.queue("search_with_filters", search_found(category, count, applied))
        stub.queue("get_options", facet_options(category, applied, count=count))
        if i > 0 or first_in_search:
            search_turns.append(tool_turn(("finish", finish_args(outcome="results"))))
        classify_turns.append(classify_turn("ok", category))
        search_turns.append(
            tool_turn(
                ("search_with_filters", {"category": category, "filters": applied}),
                ("finish", finish_args(outcome="clarify", clarify_reason="too_many")),
            )
        )
    return FakeLLMClient(turns=classify_turns), FakeLLMClient(turns=search_turns)


def chain_scripts(
    *scripts: tuple[FakeLLMClient, FakeLLMClient],
) -> tuple[FakeLLMClient, FakeLLMClient]:
    """Concatenate scripted classify/search turns of several builders (stub queues already ordered)."""
    classify: list[ScriptedTurn] = []
    search: list[ScriptedTurn] = []
    for c, s in scripts:
        classify.extend(c._turns)
        search.extend(s._turns)
    return FakeLLMClient(turns=classify), FakeLLMClient(turns=search)


def script_error() -> tuple[FakeLLMClient, FakeLLMClient]:
    classify = FakeLLMClient(
        turns=[
            ScriptedTurn(content="not-json"),
            ScriptedTurn(content="still bad"),
            ScriptedTurn(content="{"),
        ]
    )
    return classify, FakeLLMClient(turns=[])


def multi_turn_classify(dispositions: list[tuple[str, str | None]]) -> FakeLLMClient:
    return FakeLLMClient(turns=[classify_turn(d, c) for d, c in dispositions])
