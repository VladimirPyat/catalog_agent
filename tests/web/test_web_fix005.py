"""[FIX005-*] CR-001 fix_005 (API-only): card placeholders, results snapshot
without fallback, ``db_price_range`` narrow excepts, availability order from
config, route split + Russian docstrings (offline, FakeLLM + MagicMock DB)."""

from __future__ import annotations

import importlib
import inspect
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from starlette.routing import Mount
from tests.unit.agent_testlib import StubCatalog, make_runtime
from tests.web.conftest import build_client, script_clarify_too_many, script_results

from agent.config import AgentConfig
from api.cards_enrich import enrich_cards, load_cards
from api.chat_service import ChatService, MemorySessionStore
from api.chat_view import db_price_range, load_results_snapshot_rows, rows_from_cards
from api.main import create_app
from api.results_store import ResultsSnapshotStore
from api.web_config import WebConfig
from llm.fake import FakeLLMClient

SRC_API = Path(__file__).resolve().parents[2] / "src" / "api"
CYRILLIC = re.compile("[А-Яа-яЁё]")


def _db_error() -> OperationalError:
    return OperationalError("x", {}, Exception("db down"))


def _real_card(i: int) -> dict[str, Any]:
    return {
        "id": i,
        "name": f"Карта {i}",
        "price": "1000.00",
        "availability": "в наличии",
        "model_code": f"M{i}",
        "attributes": {},
    }


class CardsStub:
    """Stand-in for ``catalog.cards.cards_by_ids`` (all-or-nothing LookupError)."""

    def __init__(
        self,
        *,
        missing: set[int] | None = None,
        exc: Exception | None = None,
    ) -> None:
        self.missing = missing or set()
        self.exc = exc
        self.calls: list[list[int]] = []

    def __call__(self, _session: Any, ids: list[int]) -> list[dict[str, Any]]:
        self.calls.append(list(ids))
        if self.exc is not None:
            raise self.exc
        absent = sorted(i for i in ids if i in self.missing)
        if absent:
            raise LookupError(f"missing product ids: {absent}")
        return [_real_card(i) for i in ids]


def _assistant_messages(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [m for m in body["messages"] if m.get("role") == "assistant"]


def _has_exc_record(
    caplog: pytest.LogCaptureFixture, level: int, needle: str
) -> bool:
    return any(
        r.levelno == level and r.exc_info and needle in r.getMessage()
        for r in caplog.records
    )


# --- IMP-3 cards ----------------------------------------------------------


def test_fix005_cards_partial(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[FIX005-C1-cards-partial] missing id → not_found placeholder in place, others real."""
    stub = CardsStub(missing={102})
    monkeypatch.setattr("api.cards_enrich.cards_by_ids", stub)
    classify, search = script_results(stub_catalog, ids=[101, 102, 103])
    caplog.set_level(logging.WARNING)
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        r = client.post("/v1/chat", json={"text": "видеокарта RTX"})
    assert r.status_code == 200
    cards = r.json()["cards"]
    assert [c["id"] for c in cards] == [101, 102, 103]
    assert cards[1] == {"id": 102, "placeholder": "not_found"}
    for real in (cards[0], cards[2]):
        assert "placeholder" not in real
        assert real["name"] == f"Карта {real['id']}"
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("102" in rec.getMessage() for rec in warnings), [
        rec.getMessage() for rec in warnings
    ]


def test_fix005_cards_missing_html(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX005-C1-cards-missing-html] HTML page shows «карточка не найдена» for the missing id."""
    monkeypatch.setattr("api.cards_enrich.cards_by_ids", CardsStub(missing={102}))
    classify, search = script_results(stub_catalog, ids=[101, 102, 103])
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        client.get("/")
        post = client.post("/", data={"text": "видеокарта RTX"}, follow_redirects=False)
        page = client.get("/")
    assert post.status_code == 303
    assert page.status_code == 200
    assert "карточка не найдена" in page.text
    assert "Товар #102" in page.text
    assert "Карта 101" in page.text
    assert "Карта 103" in page.text
    assert "карточка недоступна" not in page.text


def test_fix005_cards_db_error(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[FIX005-C1-cards-db-error] SQLAlchemyError → every card unavailable, 200, ERROR log."""
    monkeypatch.setattr("api.cards_enrich.cards_by_ids", CardsStub(exc=_db_error()))
    caplog.set_level(logging.WARNING)
    classify_j, search_j = script_results(stub_catalog, ids=[101, 102])
    with build_client(
        classify=classify_j,
        search=search_j,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        r = client.post("/v1/chat", json={"text": "видеокарта RTX"})
    assert r.status_code == 200
    assert r.json()["cards"] == [
        {"id": 101, "placeholder": "unavailable"},
        {"id": 102, "placeholder": "unavailable"},
    ]
    assert _has_exc_record(caplog, logging.ERROR, "101"), [
        (rec.levelname, rec.getMessage()) for rec in caplog.records
    ]

    classify_h, search_h = script_results(stub_catalog, ids=[101, 102])
    with build_client(
        classify=classify_h,
        search=search_h,
        traces_dir=traces_dir,
        session_store=MemorySessionStore(ttl_seconds=7200, max_history_messages=50),
        web_config=web_config,
    ) as client:
        client.post("/", data={"text": "видеокарта RTX"}, follow_redirects=True)
        page = client.get("/")
    assert page.status_code == 200
    assert page.text.count("карточка недоступна") >= 2
    assert "Товар #101" in page.text and "Товар #102" in page.text


def test_fix005_cards_unexpected(monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX005-C1-cards-unexpected] RuntimeError propagates from enrich_cards."""
    monkeypatch.setattr(
        "api.cards_enrich.cards_by_ids", CardsStub(exc=RuntimeError("boom"))
    )
    with pytest.raises(RuntimeError, match="boom"):
        enrich_cards(MagicMock(), [1])


def test_fix005_cards_value_error_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX005-C1-cards-unexpected] ValueError (broken cards.yaml) is not swallowed either."""
    monkeypatch.setattr(
        "api.cards_enrich.cards_by_ids", CardsStub(exc=ValueError("bad cards.yaml"))
    )
    with pytest.raises(ValueError, match="bad cards.yaml"):
        enrich_cards(MagicMock(), [1, 2])


def test_fix005_cards_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX005-C1-cards-empty] empty ids → [] without touching the DB."""
    stub = CardsStub()
    monkeypatch.setattr("api.cards_enrich.cards_by_ids", stub)
    factory = MagicMock()
    assert enrich_cards(factory, []) == []
    assert load_cards(factory, []) == []
    assert stub.calls == []
    factory.assert_not_called()


def test_fix005_cards_load_db_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX005-C1-cards-load-db-raises] load_cards does not convert SQLAlchemyError."""
    monkeypatch.setattr("api.cards_enrich.cards_by_ids", CardsStub(exc=_db_error()))
    with pytest.raises(SQLAlchemyError):
        load_cards(MagicMock(), [1, 2])


def test_fix005_cards_load_all_found_single_batch(monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX005-C1-cards-partial] all ids found → one batch call, order kept, no placeholders."""
    stub = CardsStub()
    monkeypatch.setattr("api.cards_enrich.cards_by_ids", stub)
    cards = load_cards(MagicMock(), [3, 1, 2])
    assert [c["id"] for c in cards] == [3, 1, 2]
    assert all("placeholder" not in c for c in cards)
    assert stub.calls == [[3, 1, 2]]


def test_fix005_no_broad_except() -> None:
    """[FIX005-C1-no-broad-except] no ``except Exception`` in cards_enrich / chat_view."""
    for name in ("cards_enrich.py", "chat_view.py"):
        source = (SRC_API / name).read_text(encoding="utf-8")
        assert "except Exception" not in source, name
        assert not re.search(r"except\s*:", source), name


# --- IMP-4 snapshot -------------------------------------------------------

SnapshotFind = Callable[..., tuple[int, list[int]]]


def _find_returning(total: int, ids: list[int]) -> SnapshotFind:
    def _fake_find(
        _session: Any,
        _category: str,
        _filters: Any,
        *,
        availability_order: list[str],
        limit: int,
    ) -> tuple[int, list[int]]:
        del availability_order
        return total, ids[:limit]

    return _fake_find


def _find_raising(exc: Exception) -> SnapshotFind:
    def _fake_find(*_a: Any, **_k: Any) -> tuple[int, list[int]]:
        raise exc

    return _fake_find


def _load_real(_factory: Any, ids: list[int]) -> list[dict[str, Any]]:
    return [_real_card(i) for i in ids]


def _snapshot_cfg() -> WebConfig:
    return WebConfig(
        session_ttl_seconds=7200,
        max_history_messages=50,
        show_trace_panel=True,
        host="127.0.0.1",
        port=8080,
        results_table_min_count=5,
        results_snapshot_ttl_seconds=7200,
        results_snapshot_max_entries=64,
        results_table_page_size=3,
    )


def _snapshot_client(
    stub_catalog: StubCatalog,
    traces_dir: Path,
    session_store: MemorySessionStore,
    store: ResultsSnapshotStore,
) -> TestClient:
    """Client scripted for one results turn: 5 chat ids, count=8 > min_count=5."""
    classify, search = script_results(stub_catalog, ids=[11, 12, 13, 14, 15], count=8)
    return build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=_snapshot_cfg(),
        results_store=store,
    )


def _run_snapshot_turn(
    stub_catalog: StubCatalog,
    traces_dir: Path,
    session_store: MemorySessionStore,
    store: ResultsSnapshotStore,
) -> tuple[dict[str, Any], str]:
    with _snapshot_client(stub_catalog, traces_dir, session_store, store) as client:
        r = client.post("/v1/chat", json={"text": "видеокарта RTX"})
        assert r.status_code == 200
        page = client.get("/")
        assert page.status_code == 200
    return r.json(), page.text


def _assert_no_snapshot(body: dict[str, Any], page: str, store: ResultsSnapshotStore) -> None:
    assert body["reply"]["status"] == "results"
    for msg in _assistant_messages(body):
        assert not msg.get("results_token"), msg
    assert "Открыть все" not in page
    assert "/results/" not in page
    assert "показано 5 из 8" in page
    assert store._entries == {}


def test_fix005_snap_ok(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX005-C1-snap-ok] re-query + load_cards → token, link, paginated table."""
    ids = list(range(1, 26))
    monkeypatch.setattr("api.chat_view.find_product_ids", _find_returning(25, ids))
    monkeypatch.setattr("api.chat_view.load_cards", _load_real)
    store = ResultsSnapshotStore(ttl_seconds=7200, max_entries=8)
    with _snapshot_client(stub_catalog, traces_dir, session_store, store) as client:
        r = client.post("/v1/chat", json={"text": "видеокарта RTX"})
        token = next(
            m["results_token"] for m in _assistant_messages(r.json()) if m.get("results_token")
        )
        page = client.get("/")
        t1 = client.get(f"/results/{token}")
        t3 = client.get(f"/results/{token}?page=3")
        owner = client.cookies.get("conversation_id")
    assert owner
    assert "Открыть все 8 в таблице" in page.text
    assert f"/results/{token}" in page.text
    assert t1.status_code == 200 and t3.status_code == 200
    # limit = min(count=8, max_rows) → 8 rows, page size 3 → page 3 = rows 7..8
    assert re.search(r"Карта 1(?!\d)", t1.text)
    assert "Карта 4" not in t1.text
    assert "стр. 1" in t1.text
    assert "стр. 3" in t3.text
    assert "Карта 7" in t3.text and "Карта 8" in t3.text
    assert "Карта 9" not in t3.text
    snap = store.get(token, conversation_id=owner)
    assert snap is not None and len(snap.rows) == 8
    assert store.get(token, conversation_id="someone-else") is None


@pytest.mark.parametrize(
    "case",
    ["find_db_error", "cards_db_error", "find_value_error"],
)
def test_fix005_snap_failure_no_token(
    case: str,
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[FIX005-C1-snap-db-fail] / [-snap-cards-fail] / [-snap-value-error] → no token, ERROR log."""
    load_calls: list[list[int]] = []

    def _load_fail(_factory: Any, ids: list[int]) -> list[dict[str, Any]]:
        load_calls.append(list(ids))
        raise _db_error()

    if case == "find_db_error":
        monkeypatch.setattr("api.chat_view.find_product_ids", _find_raising(_db_error()))
        monkeypatch.setattr("api.chat_view.load_cards", _load_real)
    elif case == "cards_db_error":
        monkeypatch.setattr(
            "api.chat_view.find_product_ids", _find_returning(25, list(range(1, 26)))
        )
        monkeypatch.setattr("api.chat_view.load_cards", _load_fail)
    else:
        monkeypatch.setattr(
            "api.chat_view.find_product_ids", _find_raising(ValueError("bad filter key"))
        )
        monkeypatch.setattr("api.chat_view.load_cards", _load_real)
    caplog.set_level(logging.WARNING)
    store = ResultsSnapshotStore(ttl_seconds=7200, max_entries=8)
    body, page = _run_snapshot_turn(stub_catalog, traces_dir, session_store, store)
    _assert_no_snapshot(body, page, store)
    assert _has_exc_record(caplog, logging.ERROR, "snapshot"), [
        (rec.levelname, rec.getMessage()) for rec in caplog.records
    ]
    # Filter values must not leak into the log line (keys only).
    for rec in caplog.records:
        if "snapshot" in rec.getMessage():
            assert "AMD" not in rec.getMessage()
    if case == "cards_db_error":
        assert load_calls == [list(range(1, 9))]


def test_fix005_snap_no_ids(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[FIX005-C1-snap-no-ids] re-query returns no ids → no token, warning logged."""
    monkeypatch.setattr("api.chat_view.find_product_ids", _find_returning(25, []))
    monkeypatch.setattr("api.chat_view.load_cards", _load_real)
    caplog.set_level(logging.WARNING)
    store = ResultsSnapshotStore(ttl_seconds=7200, max_entries=8)
    body, page = _run_snapshot_turn(stub_catalog, traces_dir, session_store, store)
    _assert_no_snapshot(body, page, store)
    assert any(
        r.levelno == logging.WARNING and "no ids" in r.getMessage() for r in caplog.records
    ), [(rec.levelname, rec.getMessage()) for rec in caplog.records]


def test_fix005_snap_unit(monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX005-C1-snap-unit] direct call: every failure → None; no fallback params."""
    params = inspect.signature(load_results_snapshot_rows).parameters
    assert "fallback_cards" not in params
    assert "fallback_products" not in params

    kwargs: dict[str, Any] = {
        "category": "gpu",
        "applied": {"brand": {"$eq": "AMD"}},
        "count": 8,
        "max_rows": 500,
        "availability_order": ["in_stock"],
    }
    factory = MagicMock()

    monkeypatch.setattr("api.chat_view.find_product_ids", _find_raising(_db_error()))
    monkeypatch.setattr("api.chat_view.load_cards", _load_real)
    assert load_results_snapshot_rows(factory, **kwargs) is None

    monkeypatch.setattr("api.chat_view.find_product_ids", _find_raising(ValueError("x")))
    assert load_results_snapshot_rows(factory, **kwargs) is None

    monkeypatch.setattr("api.chat_view.find_product_ids", _find_returning(8, []))
    assert load_results_snapshot_rows(factory, **kwargs) is None

    def _load_fail(_f: Any, _ids: list[int]) -> list[dict[str, Any]]:
        raise _db_error()

    monkeypatch.setattr("api.chat_view.find_product_ids", _find_returning(8, [1, 2]))
    monkeypatch.setattr("api.chat_view.load_cards", _load_fail)
    assert load_results_snapshot_rows(factory, **kwargs) is None

    monkeypatch.setattr("api.chat_view.load_cards", _load_real)
    assert load_results_snapshot_rows(factory, **{**kwargs, "category": None}) is None
    assert load_results_snapshot_rows(factory, **{**kwargs, "count": 0}) is None

    rows = load_results_snapshot_rows(factory, **kwargs)
    assert rows is not None
    assert [r["id"] for r in rows] == [1, 2]
    assert rows[0]["name"] == "Карта 1"
    assert rows[0]["price_display"] == "1 000 ₽"


def test_fix005_snap_unexpected_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX005-C1-snap-unit] exceptions other than SQLAlchemyError/ValueError propagate."""
    monkeypatch.setattr(
        "api.chat_view.find_product_ids", _find_raising(RuntimeError("bug"))
    )
    with pytest.raises(RuntimeError, match="bug"):
        load_results_snapshot_rows(
            MagicMock(),
            category="gpu",
            applied={},
            count=8,
            max_rows=500,
            availability_order=["in_stock"],
        )


def test_fix005_snap_limit_min_count_max_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX005-C1-snap-unit] re-query limit = min(count, max_rows)."""
    seen: list[int] = []

    def _spy(_s: Any, _c: str, _f: Any, *, availability_order: list[str], limit: int) -> tuple[int, list[int]]:
        del availability_order
        seen.append(limit)
        return 100, list(range(1, limit + 1))

    monkeypatch.setattr("api.chat_view.find_product_ids", _spy)
    monkeypatch.setattr("api.chat_view.load_cards", _load_real)
    common: dict[str, Any] = {
        "category": "gpu",
        "applied": {},
        "availability_order": ["in_stock"],
    }
    load_results_snapshot_rows(MagicMock(), count=100, max_rows=30, **common)
    load_results_snapshot_rows(MagicMock(), count=7, max_rows=30, **common)
    assert seen == [30, 7]


def test_fix005_snap_placeholder_row(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX005-C1-snap-placeholder-row] not_found card → «Товар #id — карточка не найдена» row."""

    def _load_with_hole(_factory: Any, ids: list[int]) -> list[dict[str, Any]]:
        return [
            {"id": i, "placeholder": "not_found"} if i == 2 else _real_card(i) for i in ids
        ]

    monkeypatch.setattr("api.chat_view.find_product_ids", _find_returning(8, list(range(1, 9))))
    monkeypatch.setattr("api.chat_view.load_cards", _load_with_hole)
    store = ResultsSnapshotStore(ttl_seconds=7200, max_entries=8)
    with _snapshot_client(stub_catalog, traces_dir, session_store, store) as client:
        r = client.post("/v1/chat", json={"text": "видеокарта RTX"})
        token = next(
            m["results_token"] for m in _assistant_messages(r.json()) if m.get("results_token")
        )
        table = client.get(f"/results/{token}")
    assert table.status_code == 200
    assert "Товар #2 — карточка не найдена" in table.text
    assert "Карта 1" in table.text and "Карта 3" in table.text


def test_fix005_rows_from_cards_placeholders() -> None:
    """[FIX005-C1-snap-placeholder-row] row shape for both placeholder kinds."""
    rows = rows_from_cards(
        [
            {"id": 5, "placeholder": "not_found"},
            {"id": 6, "placeholder": "unavailable"},
            _real_card(7),
        ]
    )
    assert rows[0] == {
        "id": 5,
        "name": "Товар #5 — карточка не найдена",
        "price_display": None,
        "availability": "",
        "model_code": "",
    }
    assert rows[1]["name"] == "Товар #6 — карточка недоступна"
    assert rows[1]["price_display"] is None
    assert rows[2]["name"] == "Карта 7"
    assert rows[2]["price_display"] == "1 000 ₽"


# --- IMP-5 db_price_range -------------------------------------------------


class PriceStub:
    def __init__(self, behaviour: Callable[[dict[str, Any]], Any]) -> None:
        self.behaviour = behaviour
        self.calls: list[dict[str, Any]] = []

    def __call__(self, _session: Any, _category: str, filters: dict[str, Any]) -> Any:
        self.calls.append(dict(filters))
        return self.behaviour(filters)


def test_fix005_price_fallback(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """[FIX005-C1-price-fallback] ValueError with filters → category-wide range, INFO log."""

    def _beh(filters: dict[str, Any]) -> Any:
        if filters:
            raise ValueError("unknown filter key")
        return (100, 200)

    stub = PriceStub(_beh)
    monkeypatch.setattr("api.chat_view.price_range", stub)
    caplog.set_level(logging.DEBUG)
    out = db_price_range(MagicMock(), "gpu", {"brand": {"$eq": "AMD"}})
    assert out == (100, 200)
    assert stub.calls == [{"brand": {"$eq": "AMD"}}, {}]
    assert any(
        r.levelno == logging.INFO and "filters rejected" in r.getMessage()
        for r in caplog.records
    )
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_fix005_price_db_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """[FIX005-C1-price-db-error] SQLAlchemyError → None, ERROR+exc_info, no retry."""

    def _beh(_filters: dict[str, Any]) -> Any:
        raise _db_error()

    stub = PriceStub(_beh)
    monkeypatch.setattr("api.chat_view.price_range", stub)
    caplog.set_level(logging.DEBUG)
    out = db_price_range(MagicMock(), "gpu", {"brand": {"$eq": "AMD"}})
    assert out is None
    assert len(stub.calls) == 1
    assert _has_exc_record(caplog, logging.ERROR, "price_range")


def test_fix005_price_unexpected(monkeypatch: pytest.MonkeyPatch) -> None:
    """[FIX005-C1-price-unexpected] RuntimeError propagates."""

    def _beh(_filters: dict[str, Any]) -> Any:
        raise RuntimeError("bug")

    monkeypatch.setattr("api.chat_view.price_range", PriceStub(_beh))
    with pytest.raises(RuntimeError, match="bug"):
        db_price_range(MagicMock(), "gpu", {})


def test_fix005_price_status_line(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX005-C1-price-status-line] DB error in price range → status line without «по цене»."""

    def _beh(_filters: dict[str, Any]) -> Any:
        raise _db_error()

    monkeypatch.setattr("api.chat_view.price_range", PriceStub(_beh))
    classify, search = script_clarify_too_many(stub_catalog)
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        client.post("/", data={"text": "процессор Intel"}, follow_redirects=True)
        page = client.get("/")
    assert page.status_code == 200
    m = re.search(r'<p class="selection-status"[^>]*>(.*?)</p>', page.text, re.S)
    assert m, "selection status line missing"
    assert "Найдено 47 товаров" in m.group(1)
    assert "по цене" not in m.group(1)


def test_fix005_price_status_line_ok(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX005-C1-price-status-line] control: range available → «по цене от … до … ₽»."""
    monkeypatch.setattr("api.chat_view.price_range", PriceStub(lambda _f: (12000, 89999)))
    classify, search = script_clarify_too_many(stub_catalog)
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        client.post("/", data={"text": "процессор Intel"}, follow_redirects=True)
        page = client.get("/")
    assert page.status_code == 200
    assert "по цене от 12 000 до 89 999 ₽" in page.text


# --- NICE-5 availability order --------------------------------------------


def test_fix005_order_from_config(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX005-C1-order-from-config] snapshot re-query uses AgentConfig.availability_order."""
    order = ["out_of_stock", "in_stock", "on_order"]
    seen: list[Any] = []

    def _spy(
        _s: Any, _c: str, _f: Any, *, availability_order: Any, limit: int
    ) -> tuple[int, list[int]]:
        seen.append(availability_order)
        return 8, list(range(1, limit + 1))

    monkeypatch.setattr("api.chat_view.find_product_ids", _spy)
    monkeypatch.setattr("api.chat_view.load_cards", _load_real)
    classify, search = script_results(stub_catalog, ids=[11, 12, 13, 14, 15], count=8)
    rt = make_runtime(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        config=AgentConfig(
            mode="dual",
            max_results=10,
            max_ids=20,
            step_cap=6,
            json_retries=2,
            availability_order=order,
        ),
    )
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=_snapshot_cfg(),
        runtime=rt,
    ) as client:
        r = client.post("/v1/chat", json={"text": "видеокарта RTX"})
    assert r.status_code == 200
    assert seen == [order]
    assert isinstance(seen[0], list)


def test_fix005_order_required() -> None:
    """[FIX005-C1-order-required] availability_order is keyword-only and has no default."""
    param = inspect.signature(load_results_snapshot_rows).parameters["availability_order"]
    assert param.default is inspect.Parameter.empty
    assert param.kind is inspect.Parameter.KEYWORD_ONLY


def test_fix005_order_no_literal() -> None:
    """[FIX005-C1-order-no-literal] no default availability order literal in src/api."""
    pattern = re.compile(r"""["']in_stock["']\s*,\s*["']on_order["']""")
    offenders = [
        p.name for p in SRC_API.glob("*.py") if pattern.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


# --- C2: routes / modules / docstrings -------------------------------------

FROZEN_ROUTES = {
    ("/health", frozenset({"GET"}), "health"),
    ("/", frozenset({"GET"}), "chat_get"),
    ("/", frozenset({"POST"}), "chat_post"),
    ("/v1/chat", frozenset({"POST"}), "chat_json"),
    ("/v1/session/reset", frozenset({"POST"}), "session_reset"),
    ("/session/reset", frozenset({"POST"}), "session_reset_html"),
    ("/v1/hints", frozenset({"GET"}), "hints"),
    ("/v1/traces/{trace_id}", frozenset({"GET"}), "get_trace"),
    ("/results/{token}", frozenset({"GET"}), "results_table"),
}

EXPECTED_MODULE = {
    "chat_get": "api.routes_html",
    "chat_post": "api.routes_html",
    "session_reset_html": "api.routes_html",
    "health": "api.routes_json",
    "chat_json": "api.routes_json",
    "session_reset": "api.routes_json",
    "hints": "api.routes_json",
    "results_table": "api.routes_results",
    "get_trace": "api.routes_results",
}


def _api_routes(routes: list[Any]) -> list[Any]:
    """APIRoutes of an app, incl. FastAPI 0.142 lazy included routers."""
    out: list[Any] = []
    for r in routes:
        if isinstance(r, APIRoute):
            out.append(r)
        elif hasattr(r, "effective_route_contexts"):
            for ctx in r.effective_route_contexts():
                if isinstance(getattr(ctx, "original_route", None), APIRoute):
                    out.append(ctx)
    return out


@pytest.fixture
def app_routes(traces_dir: Path) -> tuple[list[Any], list[Any]]:
    rt = make_runtime(
        classify=FakeLLMClient(turns=[]),
        search=FakeLLMClient(turns=[]),
        traces_dir=traces_dir,
    )
    app = create_app(runtime=rt, traces_dir=traces_dir)
    return list(app.routes), _api_routes(list(app.routes))


def test_fix005_routes(app_routes: tuple[list[Any], list[Any]]) -> None:
    """[FIX005-routes] (path, methods, name) table equals the frozen list; /static mounted."""
    raw, api = app_routes
    table = {(r.path, frozenset(r.methods), r.name) for r in api}
    assert table == FROZEN_ROUTES
    assert len(api) == len(FROZEN_ROUTES)
    assert any(isinstance(r, Mount) and r.path == "/static" for r in raw)


def test_fix005_routes_modules(app_routes: tuple[list[Any], list[Any]]) -> None:
    """[FIX005-routes-modules] aggregator has no endpoints; routes live in their modules."""
    routes_chat = importlib.import_module("api.routes_chat")
    own_funcs = [
        name
        for name, obj in inspect.getmembers(routes_chat, inspect.isfunction)
        if obj.__module__ == "api.routes_chat"
    ]
    assert own_funcs == []
    assert hasattr(routes_chat, "router")
    _raw, api = app_routes
    by_name = {r.name: r.endpoint.__module__ for r in api}
    assert by_name == EXPECTED_MODULE


NEW_MODULES = (
    "api.http_common",
    "api.chat_page",
    "api.results_snapshot",
    "api.routes_html",
    "api.routes_json",
    "api.routes_results",
    "api.routes_chat",
)

CHAT_VIEW_PUBLIC = (
    "format_price_rub",
    "format_int_grouped",
    "clarify_append_text",
    "category_label",
    "latest_assistant_count",
    "build_clarify_facets",
    "rows_from_cards",
    "rows_from_products",
    "load_results_snapshot_rows",
    "db_price_range",
    "build_selection_status",
    "build_applied_filters",
)


def _docstring_targets() -> list[tuple[str, Any]]:
    targets: list[tuple[str, Any]] = []
    for mod_name in (*NEW_MODULES, "api.chat_view", "api.cards_enrich", "api.results_store"):
        mod = importlib.import_module(mod_name)
        targets.append((mod_name, mod))
        for name, obj in vars(mod).items():
            if name.startswith("_"):
                continue
            if (inspect.isfunction(obj) or inspect.isclass(obj)) and getattr(
                obj, "__module__", None
            ) == mod_name:
                targets.append((f"{mod_name}.{name}", obj))
    view = importlib.import_module("api.chat_view")
    targets.extend((f"api.chat_view.{n}", getattr(view, n)) for n in CHAT_VIEW_PUBLIC)
    store = importlib.import_module("api.results_store")
    for meth in ("put", "get"):
        targets.append((f"ResultsSnapshotStore.{meth}", getattr(store.ResultsSnapshotStore, meth)))
    for meth in ("set_results_token", "reset", "get_messages", "get_hints"):
        targets.append((f"ChatService.{meth}", getattr(ChatService, meth)))
    for name, obj in vars(MemorySessionStore).items():
        if not name.startswith("_") and inspect.isfunction(obj):
            targets.append((f"MemorySessionStore.{name}", obj))
    return targets


def test_fix005_docstrings() -> None:
    """[FIX005-docstrings] IMP-9 targets have non-empty Russian docstrings."""
    missing = [
        label
        for label, obj in _docstring_targets()
        if not (obj.__doc__ and obj.__doc__.strip() and CYRILLIC.search(obj.__doc__))
    ]
    assert missing == []
