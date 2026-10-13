"""[WEB-006-*] S3 UI pack fix_006: noscript facets, filter-chip removal, header price link."""

from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from tests.unit.agent_testlib import (
    StubCatalog,
    classify_turn,
    finish_args,
    make_runtime,
    search_found,
    tool_turn,
)
from tests.web.conftest import (
    build_client,
    facet_options,
    script_clarify_then_refines,
    script_clarify_then_results,
    script_clarify_too_many,
    script_out_of_scope,
    script_search_turns,
)

from agent.models import SessionState
from api.chat_service import MemorySessionStore
from api.chat_view import build_applied_filters, build_selection_status
from api.web_config import WebConfig, load_web_config
from llm.fake import FakeLLMClient

PRICE_URL = "https://example.com/sheet"
EVIL = "<script>alert(1)</script>"


class _Page(HTMLParser):
    """Collect forms, buttons/inputs/labels (with enclosing form), anchors and noscript text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.forms: list[dict[str, str | None]] = []
        self.buttons: list[dict[str, Any]] = []
        self.inputs: list[dict[str, Any]] = []
        self.labels: list[dict[str, str | None]] = []
        self.anchors: list[dict[str, Any]] = []
        self.noscript: list[str] = []
        self.tags: list[str] = []
        self._form: int | None = None
        self._button: dict[str, Any] | None = None
        self._anchor: dict[str, Any] | None = None
        self._in_noscript = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        self.tags.append(tag)
        if tag == "form":
            self.forms.append(a)
            self._form = len(self.forms) - 1
        elif tag == "button":
            self._button = {"attrs": a, "form": self._form, "text": ""}
            self.buttons.append(self._button)
        elif tag == "input":
            self.inputs.append({"attrs": a, "form": self._form})
        elif tag == "label":
            self.labels.append(a)
        elif tag == "a":
            self._anchor = {"attrs": a, "text": ""}
            self.anchors.append(self._anchor)
        elif tag == "noscript":
            self._in_noscript = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._form = None
        elif tag == "button":
            self._button = None
        elif tag == "a":
            self._anchor = None
        elif tag == "noscript":
            self._in_noscript = False

    def handle_data(self, data: str) -> None:
        if self._button is not None:
            self._button["text"] += data
        if self._anchor is not None:
            self._anchor["text"] += data
        if self._in_noscript:
            self.noscript.append(data)

    def form_of(self, button: dict[str, Any]) -> dict[str, str | None] | None:
        idx = button["form"]
        return None if idx is None else self.forms[idx]

    def facet_buttons(self) -> list[dict[str, Any]]:
        return [b for b in self.buttons if "data-append" in b["attrs"]]

    def chip_toggles(self) -> list[dict[str, Any]]:
        return [i for i in self.inputs if i["attrs"].get("name") == "remove_filter"]

    def price_links(self) -> list[dict[str, Any]]:
        return [a for a in self.anchors if a["text"].strip() == "Прайс"]


def _parse(html: str) -> _Page:
    p = _Page()
    p.feed(html)
    p.close()
    return p


def _client(
    classify: FakeLLMClient,
    search: FakeLLMClient,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    **kw: Any,
) -> TestClient:
    return build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
        **kw,
    )


def _user_contents(call: dict[str, Any]) -> list[str]:
    return [
        str(m.get("content") or "")
        for m in call["messages"]
        if m.get("role") == "user"
    ]


def _price_cfg(url: str) -> WebConfig:
    return WebConfig(
        session_ttl_seconds=7200,
        max_history_messages=50,
        show_trace_panel=True,
        price_list_url=url,
    )


# --- Clarify facets (IMP-8) ---------------------------------------------------


def test_web_006_noscript_form(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
) -> None:
    """[WEB-006-noscript-form] U1: facets are submit buttons of one POST / form."""
    classify, search = script_clarify_too_many(stub_catalog)
    with _client(classify, search, traces_dir, session_store, web_config) as client:
        client.get("/")
        client.post("/", data={"text": "процессор Intel"}, follow_redirects=True)
        page = client.get("/")
    assert page.status_code == 200
    doc = _parse(page.text)
    facets = doc.facet_buttons()
    assert facets, "no facet buttons rendered"
    intel = [b for b in facets if b["attrs"].get("data-append") == "Бренд: Intel"]
    assert len(intel) == 1
    btn = intel[0]["attrs"]
    assert btn.get("type") == "submit"
    assert btn.get("name") == "text"
    assert btn.get("value") == "Бренд: Intel"
    # All facets live in one POST / form carrying data-clarify-compose.
    form_ids = {b["form"] for b in facets}
    assert len(form_ids) == 1 and None not in form_ids
    form = doc.form_of(facets[0])
    assert form is not None
    assert (form.get("method") or "").lower() == "post"
    assert form.get("action") in ("/", "http://testserver/")
    assert "data-clarify-compose" in form
    for b in facets:
        assert b["attrs"].get("type") == "submit"
        assert b["attrs"].get("value") == b["attrs"].get("data-append")
    assert "details" in doc.tags and "summary" in doc.tags
    noscript = " ".join(doc.noscript)
    assert "отправляет" in noscript
    assert "неактивны" not in page.text


def test_web_006_noscript_post(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
) -> None:
    """[WEB-006-noscript-post] U2: posting a facet value = a normal text turn."""
    classify, search = script_clarify_then_results(stub_catalog)
    with _client(classify, search, traces_dir, session_store, web_config) as client:
        client.get("/")
        client.post("/", data={"text": "процессор Intel"}, follow_redirects=True)
        page1 = client.get("/")
        facet = next(
            b for b in _parse(page1.text).facet_buttons()
            if b["attrs"].get("value") == "Бренд: Intel"
        )
        submitted = facet["attrs"]["value"]
        post = client.post(
            "/", data={facet["attrs"]["name"]: submitted}, follow_redirects=False
        )
        assert post.status_code == 303
        assert post.headers.get("location") == "/"
        page2 = client.get("/")
    assert page2.status_code == 200
    assert "msg--status-results" in page2.text
    # User message «Бренд: Intel» is in history (newest first: before the clarify turn).
    assert page2.text.count("Бренд: Intel") >= 1
    assert "data-clarify-compose" not in page2.text
    assert len(search.calls) == 2
    assert any("Бренд: Intel" in c for c in _user_contents(search.calls[-1]))


def test_web_006_js_compose(
    traces_dir: Path, session_store: MemorySessionStore, web_config: WebConfig
) -> None:
    """[WEB-006-js-compose] U3: JS intercepts facet clicks and composes.

    fix_008: chips are CSS checkbox toggles — no JS handler for them.
    """
    classify, search = script_out_of_scope()
    with _client(classify, search, traces_dir, session_store, web_config) as client:
        page = client.get("/")
        js = client.get("/static/js/clarify_compose.js")
    assert js.status_code == 200
    for needle in (
        "preventDefault",
        "data-clarify-compose",
        "data-append",
        "chat-text",
    ):
        assert needle in js.text, needle
    for needle in ("data-filters-compose", "data-remove-phrase"):
        assert needle not in js.text, needle
    assert '<script type="module"' in page.text
    assert "clarify_compose.js" in page.text


# --- «Уже учтено» chips --------------------------------------------------------

_TURN1 = {"brand": {"$eq": "Intel"}}
_TURN2 = {"brand": {"$eq": "Intel"}, "price": {"$lte": 15000}}


def _brand_label(rt: Any) -> str:
    cat = rt.tool_ctx.taxonomy.category("cpu")
    assert cat is not None
    attr = cat.attribute("brand")
    return attr.label if attr is not None else "brand"


def _chip_labels(html: str) -> list[str]:
    return [
        i["attrs"]["aria-label"].removeprefix("Убрать фильтр ").partition(": ")[0].strip()
        for i in _parse(html).chip_toggles()
    ]


def test_web_006_chips_eq_applied_and_markup(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[WEB-006-chips-eq-applied] U4 + [WEB-006-refine-keeps] U7 (+ A1: none after results).

    Turn 1 = clarify/too_many with ``{brand}`` (session stays in ``search``),
    turn 2 = refine adding price → results ``{brand, price}``.
    """
    monkeypatch.setattr("api.chat_view.price_range", lambda *_a, **_k: None)
    classify, search = script_clarify_then_refines(stub_catalog, _TURN1, [_TURN2])
    rt = make_runtime(classify=classify, search=search, traces_dir=traces_dir)
    brand = _brand_label(rt)
    with _client(
        classify, search, traces_dir, session_store, web_config, runtime=rt
    ) as client:
        r1 = client.post("/v1/chat", json={"text": "процессор Intel"})
        page1 = client.get("/")
        r2 = client.post("/v1/chat", json={"text": "только до 15000"})
        page2 = client.get("/")
    for r, page in ((r1, page1), (r2, page2)):
        assert r.status_code == 200 and page.status_code == 200
    assert r1.json()["reply"]["status"] == "clarify"
    assert r2.json()["reply"]["status"] == "results"
    assert r1.json()["reply"]["applied"] == _TURN1
    assert r2.json()["reply"]["applied"] == _TURN2
    # Clarify page: chips == reply.applied.
    assert _chip_labels(page1.text) == [brand]
    assert 'class="selection-status"' in page1.text
    # Results page (A1): selection block hidden although reply.applied is non-empty.
    _assert_selection_hidden(page2.text)

    # U7: refine search call carries the previous turn's applied.
    refine_user = _user_contents(search.calls[-1])
    expected = "Current filters: " + json.dumps(_TURN1, ensure_ascii=False)
    assert any(expected in c and "только до 15000" in c for c in refine_user), refine_user


def test_web_006_chip_remove_markup(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[WEB-006-chip-remove-markup] U5 on a clarify page with two applied keys.

    fix_008: chips are unchecked ``remove_filter`` checkboxes inside ``form.chat-form``.
    """
    monkeypatch.setattr("api.chat_view.price_range", lambda *_a, **_k: None)
    classify, search = script_clarify_then_refines(stub_catalog, _TURN2, [])
    rt = make_runtime(classify=classify, search=search, traces_dir=traces_dir)
    brand = _brand_label(rt)
    with _client(
        classify, search, traces_dir, session_store, web_config, runtime=rt
    ) as client:
        r1 = client.post("/v1/chat", json={"text": "процессор Intel до 15000"})
        page = client.get("/")
    assert r1.status_code == 200 and page.status_code == 200
    assert r1.json()["reply"]["status"] == "clarify"
    assert r1.json()["reply"]["applied"] == _TURN2
    assert sorted(_chip_labels(page.text)) == sorted([brand, "Цена"])

    doc = _parse(page.text)
    chips = doc.chip_toggles()
    assert len(chips) == 2
    assert {c["attrs"]["value"] for c in chips} == {"brand", "price"}
    form_ids = {c["form"] for c in chips}
    assert len(form_ids) == 1 and None not in form_ids
    form = doc.form_of(chips[0])
    assert form is not None
    assert "chat-form" in (form.get("class") or "").split()
    assert (form.get("method") or "").lower() == "post"
    assert form.get("action") in ("/", "http://testserver/")
    assert "data-clarify-compose" not in form
    label_for = {lab.get("for") for lab in doc.labels}
    ids = [c["attrs"].get("id") for c in chips]
    assert len(set(ids)) == len(ids)
    for c in chips:
        a = c["attrs"]
        assert a.get("type") == "checkbox"
        assert "checked" not in a
        assert (a.get("aria-label") or "").startswith("Убрать фильтр")
        assert "data-append" not in a
        assert a.get("id") in label_for
    assert f"Убрать фильтр {brand}: Intel" in {c["attrs"]["aria-label"] for c in chips}
    for needle in ("remove_text", "убери фильтр", "data-remove-phrase", "data-filters-compose"):
        assert needle not in page.text, needle
    assert "до 15 000" in page.text


def _assert_selection_hidden(html: str) -> None:
    """A1: no status line, no «Уже учтено» block, no «×», no empty-state text."""
    assert _parse(html).chip_toggles() == []
    for needle in (
        "applied-filters__remove",
        'name="remove_filter"',
        "Уже учтено",
        'class="selection-status"',
        "фильтры пока не заданы",
    ):
        assert needle not in html, needle


def _assert_selection_shown(html: str) -> None:
    assert _parse(html).chip_toggles()
    for needle in (
        'class="selection-status"',
        "Уже учтено",
        "applied-filters__remove",
        'name="remove_filter"',
    ):
        assert needle in html, needle


def _script_clarify_twice(
    stub: StubCatalog, first: dict[str, Any], second: dict[str, Any]
) -> tuple[FakeLLMClient, FakeLLMClient]:
    """Turn 1: clarify/too_many with ``first``; turn 2 (refine): clarify/empty with ``second``.

    A second ``too_many`` is turned into results by the one-clarify budget.
    """
    stub.queue("search_with_filters", search_found("cpu", 47, first))
    stub.queue("get_options", facet_options("cpu", first, count=47))
    stub.queue("search_with_filters", search_found("cpu", 0, second))
    turns = [
        tool_turn(
            ("search_with_filters", {"category": "cpu", "filters": first}),
            ("finish", finish_args(outcome="clarify", clarify_reason="too_many")),
        ),
        tool_turn(
            ("search_with_filters", {"category": "cpu", "filters": second}),
            ("finish", finish_args(outcome="clarify", clarify_reason="empty")),
        ),
    ]
    classify = FakeLLMClient(turns=[classify_turn("ok", "cpu"), classify_turn("ok", "cpu")])
    return classify, FakeLLMClient(turns=turns)


def test_web_006_chip_remove_post(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[WEB-006-chip-remove-post] U6: a ticked chip reaches the agent as reduced applied.

    Chips come from a clarify turn (session in ``search``) → removal is a refine;
    the removal turn returns ``results`` → A1: the selection block is hidden.
    """
    monkeypatch.setattr("api.chat_view.price_range", lambda *_a, **_k: None)
    classify, search = script_clarify_then_refines(stub_catalog, _TURN2, [_TURN1])
    after = _assert_chip_removal_reaches_agent(
        classify, search, traces_dir, session_store, web_config
    )
    assert "msg--status-results" in after
    _assert_selection_hidden(after)


def test_web_006_chip_remove_post_clarify(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[WEB-006-chip-remove-post] U6: removal turn returns clarify → chips follow new applied."""
    monkeypatch.setattr("api.chat_view.price_range", lambda *_a, **_k: None)
    classify, search = _script_clarify_twice(stub_catalog, _TURN2, _TURN1)
    after = _assert_chip_removal_reaches_agent(
        classify, search, traces_dir, session_store, web_config
    )
    assert "msg--status-clarify" in after
    labels = _chip_labels(after)
    assert "Цена" not in labels
    assert len(labels) == 1


def test_web_006_selection_hidden_after_results(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[WEB-006-hidden-after-results] A1-1 (was DEF-006-1, closed as expected behaviour).

    After ``results`` the next query is a new search: no status line, chips or «×»;
    a typed follow-up goes through the classifier without ``Current filters``.
    """
    monkeypatch.setattr("api.chat_view.price_range", lambda *_a, **_k: None)
    amd = {"brand": {"$eq": "AMD"}}
    classify, search = script_search_turns(stub_catalog, [_TURN2, amd])
    with _client(classify, search, traces_dir, session_store, web_config) as client:
        r1 = client.post("/v1/chat", json={"text": "процессор Intel до 15000"})
        page = client.get("/")
        classify_calls = len(classify.calls)
        post = client.post("/", data={"text": "процессор AMD"}, follow_redirects=False)
        assert post.status_code == 303
    assert r1.status_code == 200 and page.status_code == 200
    assert r1.json()["reply"]["status"] == "results"
    assert r1.json()["reply"]["applied"] == _TURN2
    _assert_selection_hidden(page.text)
    assert "data-clarify-compose" not in page.text
    assert not _parse(page.text).facet_buttons()
    assert len(classify.calls) == classify_calls + 1
    assert any("процессор AMD" in c for c in _user_contents(classify.calls[-1]))
    contents = _user_contents(search.calls[-1])
    assert any("процессор AMD" in c for c in contents), contents
    assert not any("Current filters:" in c for c in contents), contents


def test_web_006_clarify_then_results_selection(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[WEB-006-clarify-then-results-selection] A1-2: block after clarify, gone after results."""
    monkeypatch.setattr("api.chat_view.price_range", lambda *_a, **_k: None)
    classify, search = script_clarify_then_results(stub_catalog)
    with _client(classify, search, traces_dir, session_store, web_config) as client:
        r1 = client.post("/v1/chat", json={"text": "процессор Intel"})
        page1 = client.get("/")
        r2 = client.post("/v1/chat", json={"text": "бренд AMD"})
        page2 = client.get("/")
    assert r1.json()["reply"]["status"] == "clarify"
    assert r2.json()["reply"]["status"] == "results"
    assert r2.json()["reply"]["applied"]
    _assert_selection_shown(page1.text)
    _assert_selection_hidden(page2.text)


@pytest.mark.parametrize(
    ("phase", "chips", "has_status"), [("search", 1, True), ("classify", 0, False)]
)
def test_web_006_view_phase_gate(
    traces_dir: Path, phase: str, chips: int, has_status: bool
) -> None:
    """[WEB-006-view-phase-gate] A1-3: chat_view helpers gated on ``phase == "search"``."""
    classify, search = script_out_of_scope()
    rt = make_runtime(classify=classify, search=search, traces_dir=traces_dir)
    state = SessionState(
        phase=phase,  # type: ignore[arg-type]
        category="cpu",
        applied={"brand": {"$eq": "Intel"}},
        count=5,
    )
    items = build_applied_filters(rt.tool_ctx.taxonomy, state)
    status = build_selection_status(
        state=state, messages=[], label="Процессоры", price_bounds=None
    )
    assert len(items) == chips
    if has_status:
        assert items[0] == {"key": "brand", "label": _brand_label(rt), "value": "Intel"}
        assert status == "Найдено 5 товаров в категории Процессоры"
    else:
        assert items == []
        assert status is None


def _assert_chip_removal_reaches_agent(
    classify: FakeLLMClient,
    search: FakeLLMClient,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
) -> str:
    with _client(classify, search, traces_dir, session_store, web_config) as client:
        client.get("/")
        client.post("/", data={"text": "процессор Intel до 15000"}, follow_redirects=True)
        page = client.get("/")
        price_chip = next(
            i for i in _parse(page.text).chip_toggles()
            if (i["attrs"].get("aria-label") or "").startswith("Убрать фильтр Цена")
        )
        key = price_chip["attrs"]["value"]
        text = "покажи варианты"
        post = client.post(
            "/", data={"text": text, "remove_filter": key}, follow_redirects=False
        )
        assert post.status_code == 303
        after = client.get("/")
    assert after.status_code == 200
    assert key == "price"
    contents = _user_contents(search.calls[-1])
    current = "Current filters: " + json.dumps(_TURN1, ensure_ascii=False)
    assert any(current in c and text in c for c in contents), (
        f"reduced filters did not reach the search LLM with the user text: {contents!r}"
    )
    assert not any("убери фильтр" in c for c in contents), contents
    return after.text


def test_web_006_chips_empty_state(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[WEB-006-chip-remove-markup] U5 edge: empty applied → no chip form, empty-state text."""
    monkeypatch.setattr("api.chat_view.price_range", lambda *_a, **_k: None)
    stub_catalog.queue("search_with_filters", search_found("cpu", 47, {}))
    stub_catalog.queue("get_options", facet_options("cpu", {}, count=47))
    classify = FakeLLMClient(turns=[classify_turn("ok", "cpu")])
    search = FakeLLMClient(
        turns=[
            tool_turn(
                ("search_with_filters", {"category": "cpu", "filters": {}}),
                ("finish", finish_args(outcome="clarify", clarify_reason="too_many")),
            )
        ]
    )
    with _client(classify, search, traces_dir, session_store, web_config) as client:
        client.get("/")
        client.post("/", data={"text": "процессор"}, follow_redirects=True)
        page = client.get("/")
    assert page.status_code == 200
    assert "фильтры пока не заданы" in page.text
    assert 'name="remove_filter"' not in page.text
    assert not _parse(page.text).chip_toggles()


# --- Header «Прайс» link -------------------------------------------------------


def test_web_006_price_off(
    traces_dir: Path, session_store: MemorySessionStore, web_config: WebConfig
) -> None:
    """[WEB-006-price-off] P1: empty price_list_url → no link; no /dev/price-list route."""
    assert web_config.price_list_url == ""
    classify, search = script_out_of_scope()
    with _client(classify, search, traces_dir, session_store, web_config) as client:
        page = client.get("/")
        dev = client.get("/dev/price-list")
    assert page.status_code == 200
    assert not _parse(page.text).price_links()
    assert "site-header__link" not in page.text
    assert dev.status_code == 404


def test_web_006_price_url(
    traces_dir: Path, session_store: MemorySessionStore
) -> None:
    """[WEB-006-price-url] P2: link on / and on the 404 results page."""
    cfg = _price_cfg(PRICE_URL)
    classify, search = script_out_of_scope()
    with _client(classify, search, traces_dir, session_store, cfg) as client:
        chat = client.get("/")
        missing = client.get("/results/deadbeefdeadbeefdeadbeefdeadbeef")
    assert chat.status_code == 200
    assert missing.status_code == 404
    for page in (chat, missing):
        links = _parse(page.text).price_links()
        assert len(links) == 1, page.text[:500]
        a = links[0]["attrs"]
        assert a.get("href") == PRICE_URL
        assert a.get("target") == "_blank"
        assert a.get("rel") == "noopener noreferrer"
        assert "UndefinedError" not in page.text


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "ftp://x", "docs/1sm_price.xlsx", " https://x"])
def test_web_006_price_bad_url(bad: str) -> None:
    """[WEB-006-price-bad-url] P3: non-http(s) price_list_url → ValidationError."""
    with pytest.raises(ValidationError):
        _price_cfg(bad)


@pytest.mark.parametrize("ok", ["", "http://example.com/x", PRICE_URL])
def test_web_006_price_ok_url(ok: str) -> None:
    """[WEB-006-price-bad-url] P3 positive: empty / http(s) accepted."""
    assert _price_cfg(ok).price_list_url == ok


def test_web_006_config_file() -> None:
    """[WEB-006-config-file] P4: repo web.yaml has the Google Sheets link, no price_list_path."""
    root = Path(__file__).resolve().parents[2]
    cfg = load_web_config(root / "config" / "web.yaml")
    assert cfg.price_list_url.startswith("https://docs.google.com/spreadsheets/")
    raw = (root / "config" / "web.yaml").read_text(encoding="utf-8")
    assert "price_list_path" not in raw
    assert "price_list_path" not in WebConfig.model_fields
    with pytest.raises(ValidationError):
        WebConfig(price_list_path="docs/1sm_price.xlsx")  # type: ignore[call-arg]


# --- Escaping -------------------------------------------------------------------


def test_web_006_escape(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[WEB-006-escape] S1: <script> in chip value / facet value escaped everywhere."""
    monkeypatch.setattr("api.chat_view.price_range", lambda *_a, **_k: None)
    applied = {"brand": {"$eq": EVIL}}
    options = facet_options("cpu", applied, count=47)
    options["options"][0]["values"].append({"value": EVIL, "count": 3})
    stub_catalog.queue("search_with_filters", search_found("cpu", 47, applied))
    stub_catalog.queue("get_options", options)
    classify = FakeLLMClient(turns=[classify_turn("ok", "cpu")])
    search = FakeLLMClient(
        turns=[
            tool_turn(
                ("search_with_filters", {"category": "cpu", "filters": applied}),
                ("finish", finish_args(outcome="clarify", clarify_reason="too_many")),
            )
        ]
    )
    with _client(classify, search, traces_dir, session_store, web_config) as client:
        client.get("/")
        client.post("/", data={"text": "процессор"}, follow_redirects=True)
        page = client.get("/")
    assert page.status_code == 200
    assert EVIL not in page.text
    assert "<script>alert" not in page.text
    assert "&lt;script&gt;" in page.text
    doc = _parse(page.text)
    evil_facets = [b for b in doc.facet_buttons() if EVIL in b["attrs"]["data-append"]]
    assert evil_facets, "facet with <script> value not rendered"
    for b in evil_facets:
        assert b["attrs"]["value"] == b["attrs"]["data-append"]
        assert b["attrs"]["value"].endswith(EVIL)
    chips = doc.chip_toggles()
    assert len(chips) == 1
    assert chips[0]["attrs"]["value"] == "brand"
    assert chips[0]["attrs"]["aria-label"].endswith(f": {EVIL}")
