"""[FIX008-*] Chip toggles `remove_filter(s)`, category label in messages, console logging."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tests.unit.agent_testlib import LABELS, StubCatalog, make_runtime
from tests.web.conftest import (
    build_client,
    script_clarify_then_refines,
    script_clarify_too_many,
    script_out_of_scope,
    script_results,
    script_search_turns,
)

from agent.models import SessionState
from api.chat_service import WEB_CHANNEL, ChatService, MemorySessionStore
from api.web_config import WebConfig
from core.log_setup import HANDLER_NAME
from llm.fake import FakeLLMClient

COOKIE = "conversation_id"
EVIL = "<script>alert(1)</script>"
BRAND = {"brand": {"$eq": "Intel"}}
PRICE = {"price": {"$lte": 15000}}
BOTH = {**BRAND, **PRICE}
SERVICE_LOGGER = "api.chat_service"


# --- helpers --------------------------------------------------------------------


class _Doc(HTMLParser):
    """Forms with their inputs/textareas/buttons/fieldsets/labels (stdlib parser)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.forms: list[dict[str, Any]] = []
        self.inputs: list[dict[str, Any]] = []
        self.buttons: list[dict[str, Any]] = []
        self.labels: list[dict[str, Any]] = []
        self._form: dict[str, Any] | None = None
        self._button: dict[str, Any] | None = None
        self._label: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "form":
            self._form = {"attrs": a, "children": []}
            self.forms.append(self._form)
            return
        node: dict[str, Any] = {"tag": tag, "attrs": a, "form": self._form, "text": ""}
        if self._form is not None:
            self._form["children"].append(node)
        if tag == "input":
            self.inputs.append(node)
        elif tag == "button":
            self._button = node
            self.buttons.append(node)
        elif tag == "label":
            self._label = node
            self.labels.append(node)

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._form = None
        elif tag == "button":
            self._button = None
        elif tag == "label":
            self._label = None

    def handle_data(self, data: str) -> None:
        for node in (self._button, self._label):
            if node is not None:
                node["text"] += data

    def chat_forms(self) -> list[dict[str, Any]]:
        return [
            f for f in self.forms if "chat-form" in (f["attrs"].get("class") or "").split()
        ]

    def toggles(self) -> list[dict[str, Any]]:
        return [i for i in self.inputs if i["attrs"].get("name") == "remove_filter"]


def _doc(html: str) -> _Doc:
    d = _Doc()
    d.feed(html)
    d.close()
    return d


class _Recorder:
    """Wrap ``api.chat_service.handle_turn``: copy session state on entry, then delegate."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import api.chat_service as cs

        self.entries: list[dict[str, Any]] = []
        real = cs.handle_turn

        def _rec(text: str, session: SessionState | None, ctx: Any) -> Any:
            snap = session.model_copy(deep=True) if session is not None else None
            self.entries.append({"text": text, "state": snap})
            return real(text, session, ctx)

        monkeypatch.setattr("api.chat_service.handle_turn", _rec)

    @property
    def last(self) -> dict[str, Any]:
        assert self.entries, "handle_turn was not called"
        return self.entries[-1]

    def last_applied(self) -> dict[str, Any]:
        state = self.last["state"]
        assert state is not None
        return dict(state.applied)


def _user_contents(call: dict[str, Any]) -> list[str]:
    return [str(m.get("content") or "") for m in call["messages"] if m.get("role") == "user"]


def _current_filters(applied: dict[str, Any]) -> str:
    return "Current filters: " + json.dumps(applied, ensure_ascii=False)


def _removal_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        r
        for r in caplog.records
        if r.name == SERVICE_LOGGER and r.getMessage().startswith("remove_filters")
    ]


def _stored(store: MemorySessionStore, client: TestClient) -> SessionState:
    cid = client.cookies.get(COOKIE)
    assert cid
    return store.get_or_create(WEB_CHANNEL, cid).state


@pytest.fixture
def no_price_range(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.chat_view.price_range", lambda *_a, **_k: None)


@pytest.fixture
def clarify_both(
    stub_catalog: StubCatalog,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    no_price_range: None,
) -> Iterator[tuple[TestClient, FakeLLMClient]]:
    """Client after turn 1 = clarify/too_many with ``{brand, price}`` (phase search).

    Turn 2 (refine) is scripted to return results with ``{price}``.
    """
    classify, search = script_clarify_then_refines(stub_catalog, BOTH, [PRICE])
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        r = client.post("/v1/chat", json={"text": "процессор Intel до 15000"})
        assert r.status_code == 200
        assert r.json()["reply"]["status"] == "clarify"
        assert r.json()["reply"]["applied"] == BOTH
        state = _stored(session_store, client)
        assert state.phase == "search"
        yield client, search


# --- A: markup -------------------------------------------------------------------


def test_fix008_a_markup(clarify_both: tuple[TestClient, FakeLLMClient]) -> None:
    """[FIX008-A-markup] Chips = unchecked remove_filter checkboxes inside form.chat-form."""
    client, _search = clarify_both
    page = client.get("/")
    assert page.status_code == 200
    html = page.text
    doc = _doc(html)
    chat_forms = doc.chat_forms()
    assert len(chat_forms) == 1
    form = chat_forms[0]
    assert (form["attrs"].get("method") or "").lower() == "post"
    children = form["children"]
    assert any(c["tag"] == "textarea" and c["attrs"].get("id") == "chat-text" for c in children)
    fieldsets = [
        c for c in children
        if c["tag"] == "fieldset" and "applied-filters" in (c["attrs"].get("class") or "").split()
    ]
    assert len(fieldsets) == 1
    submits = [b for b in doc.buttons if b["form"] is form and b["text"].strip() == "Отправить"]
    assert len(submits) == 1

    toggles = doc.toggles()
    assert len(toggles) == 2
    assert all(t["form"] is form for t in toggles)
    assert {t["attrs"]["value"] for t in toggles} == {"brand", "price"}
    ids = [t["attrs"].get("id") for t in toggles]
    assert all(ids) and len(set(ids)) == len(ids)
    labels_for = {lab["attrs"].get("for"): lab["text"].strip() for lab in doc.labels}
    for t in toggles:
        a = t["attrs"]
        assert a.get("type") == "checkbox"
        assert "checked" not in a
        assert (a.get("aria-label") or "").startswith("Убрать фильтр")
        assert labels_for.get(a["id"]) == "×"

    for needle in ("remove_text", "убери фильтр", "data-remove-phrase", "data-filters-compose"):
        assert needle not in html, needle

    facets = [b for b in doc.buttons if "data-append" in b["attrs"]]
    assert facets, "clarify facets must still render"
    for b in facets:
        assert b["attrs"].get("name") == "text"
        assert b["attrs"].get("type") == "submit"
        assert b["form"] is not form


def test_fix008_a_empty_state(
    stub_catalog: StubCatalog,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    no_price_range: None,
) -> None:
    """[FIX008-A-empty-state] clarify with applied == {} → empty-state text, no toggles."""
    classify, search = script_clarify_then_refines(stub_catalog, {}, [])
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        r = client.post("/v1/chat", json={"text": "процессор"})
        page = client.get("/")
    assert r.json()["reply"]["status"] == "clarify"
    assert page.status_code == 200
    assert "фильтры пока не заданы" in page.text
    assert 'name="remove_filter"' not in page.text
    assert not _doc(page.text).toggles()


def test_fix008_a_js(
    traces_dir: Path, session_store: MemorySessionStore, web_config: WebConfig
) -> None:
    """[FIX008-A-js] clarify_compose.js keeps facet compose, drops chip compose."""
    classify, search = script_out_of_scope()
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        js = client.get("/static/js/clarify_compose.js")
    assert js.status_code == 200
    for needle in ("preventDefault", "data-append", "data-clarify-compose", "chat-text"):
        assert needle in js.text, needle
    for needle in ("data-remove-phrase", "data-filters-compose"):
        assert needle not in js.text, needle


def test_fix008_a_css(
    traces_dir: Path, session_store: MemorySessionStore, web_config: WebConfig
) -> None:
    """[FIX008-A-css] Toggle class + :checked rule (works without JS)."""
    classify, search = script_out_of_scope()
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        css = client.get("/static/css/chat.css")
    assert css.status_code == 200
    assert "applied-filters__toggle" in css.text
    assert re.search(r"\.applied-filters__toggle:checked\s*~", css.text)
    hidden_rule = re.search(r"\.applied-filters__toggle\s*\{([^}]*)\}", css.text)
    assert hidden_rule is not None
    assert "display: none" not in hidden_rule.group(1).replace("display:none", "display: none")


# --- A: POST / removal -----------------------------------------------------------


def test_fix008_a_post_one(
    clarify_both: tuple[TestClient, FakeLLMClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX008-A-post-one] remove_filter=brand → applied {price} at handle_turn entry."""
    client, search = clarify_both
    rec = _Recorder(monkeypatch)
    post = client.post(
        "/", data={"text": "дешевле", "remove_filter": "brand"}, follow_redirects=False
    )
    assert post.status_code == 303
    assert rec.last["text"] == "дешевле"
    assert rec.last_applied() == PRICE
    contents = _user_contents(search.calls[-1])
    assert any(_current_filters(PRICE) in c and "дешевле" in c for c in contents), contents
    assert not any('"brand"' in c for c in contents), contents
    assert not any("убери фильтр" in c for c in contents), contents


def test_fix008_a_post_all(
    clarify_both: tuple[TestClient, FakeLLMClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX008-A-post-all] repeated remove_filter → applied {} → no Current filters."""
    client, search = clarify_both
    rec = _Recorder(monkeypatch)
    post = client.post(
        "/",
        data={"text": "дешевле", "remove_filter": ["brand", "price"]},
        follow_redirects=False,
    )
    assert post.status_code == 303
    assert rec.last_applied() == {}
    contents = _user_contents(search.calls[-1])
    assert any("дешевле" in c for c in contents), contents
    assert not any("Current filters:" in c for c in contents), contents


def test_fix008_a_unknown(
    clarify_both: tuple[TestClient, FakeLLMClient],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[FIX008-A-unknown] unknown key ignored, logged keys-only, conv id truncated."""
    client, _search = clarify_both
    cid = client.cookies.get(COOKIE)
    assert cid and len(cid) > 8
    rec = _Recorder(monkeypatch)
    caplog.set_level(logging.INFO, logger=SERVICE_LOGGER)
    post = client.post(
        "/",
        data={"text": "дешевле", "remove_filter": ["nope", "brand"]},
        follow_redirects=False,
    )
    assert post.status_code == 303
    assert rec.last_applied() == PRICE
    records = _removal_records(caplog)
    assert len(records) == 1
    rec_log = records[0]
    assert rec_log.levelno == logging.INFO
    msg = rec_log.getMessage()
    assert "removed=['brand']" in msg
    assert "ignored=['nope']" in msg
    assert "phase=search" in msg
    assert cid[:8] in msg
    assert cid not in msg
    for value in ("Intel", "15000", "$eq", "$lte"):
        assert value not in msg, value


def test_fix008_a_value_not_key(
    clarify_both: tuple[TestClient, FakeLLMClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX008-A-value-not-key] a chip value/phrase is not a key → ignored."""
    client, _search = clarify_both
    rec = _Recorder(monkeypatch)
    post = client.post(
        "/",
        data={"text": "дешевле", "remove_filter": "Бренд: Intel"},
        follow_redirects=False,
    )
    assert post.status_code == 303
    assert rec.last_applied() == BOTH


def test_fix008_a_blank_and_duplicate_keys(
    clarify_both: tuple[TestClient, FakeLLMClient],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[FIX008-A-unknown] edge: blanks dropped, ``" brand "`` stripped, duplicates once."""
    client, _search = clarify_both
    rec = _Recorder(monkeypatch)
    caplog.set_level(logging.INFO, logger=SERVICE_LOGGER)
    post = client.post(
        "/",
        data={"text": "дешевле", "remove_filter": ["", " brand ", "brand"]},
        follow_redirects=False,
    )
    assert post.status_code == 303
    assert rec.last_applied() == PRICE
    records = _removal_records(caplog)
    assert len(records) == 1
    assert "removed=['brand'] ignored=[]" in records[0].getMessage()


def test_fix008_a_phase_after_results(
    stub_catalog: StubCatalog,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    no_price_range: None,
) -> None:
    """[FIX008-A-phase] (1) after results (phase classify) nothing is removed."""
    classify, search = script_search_turns(stub_catalog, [BOTH, BRAND])
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        r1 = client.post("/v1/chat", json={"text": "процессор Intel до 15000"})
        assert r1.json()["reply"]["status"] == "results"
        before = _stored(session_store, client).model_copy(deep=True)
        assert before.phase == "classify"
        rec = _Recorder(monkeypatch)
        caplog.set_level(logging.INFO, logger=SERVICE_LOGGER)
        post = client.post(
            "/", data={"text": "ещё", "remove_filter": "brand"}, follow_redirects=False
        )
    assert post.status_code == 303
    assert rec.last_applied() == dict(before.applied)
    records = _removal_records(caplog)
    assert len(records) == 1
    msg = records[0].getMessage()
    assert "phase=classify" in msg
    assert "removed=[]" in msg and "ignored=['brand']" in msg


def test_fix008_a_phase_fresh_session(
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[FIX008-A-phase] (2) fresh session → ignored, 303."""
    classify, search = script_out_of_scope()
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        rec = _Recorder(monkeypatch)
        caplog.set_level(logging.INFO, logger=SERVICE_LOGGER)
        post = client.post(
            "/", data={"text": "привет", "remove_filter": "brand"}, follow_redirects=False
        )
    assert post.status_code == 303
    assert rec.last_applied() == {}
    records = _removal_records(caplog)
    assert len(records) == 1
    msg = records[0].getMessage()
    assert "phase=classify" in msg and "ignored=['brand']" in msg


def test_fix008_a_empty_text(
    clarify_both: tuple[TestClient, FakeLLMClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX008-A-empty-text] empty text + remove_filter → 400, no turn, chips intact."""
    client, _search = clarify_both
    rec = _Recorder(monkeypatch)
    for text in ("", "   "):
        post = client.post(
            "/", data={"text": text, "remove_filter": "brand"}, follow_redirects=False
        )
        assert post.status_code == 400
        assert "Введите текст сообщения." in post.text
    assert rec.entries == []
    page = client.get("/")
    assert {t["attrs"]["value"] for t in _doc(page.text).toggles()} == {"brand", "price"}


# --- A: JSON ---------------------------------------------------------------------


def test_fix008_a_json(
    clarify_both: tuple[TestClient, FakeLLMClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX008-A-json] POST /v1/chat remove_filters → same as post-one."""
    client, search = clarify_both
    rec = _Recorder(monkeypatch)
    r = client.post("/v1/chat", json={"text": "дешевле", "remove_filters": ["brand"]})
    assert r.status_code == 200
    assert rec.last["text"] == "дешевле"
    assert rec.last_applied() == PRICE
    contents = _user_contents(search.calls[-1])
    assert any(_current_filters(PRICE) in c for c in contents), contents


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"text": "x", "remove_filters": "brand"}, 422),
        ({"text": "x", "remove_filter": ["brand"]}, 422),
        ({"text": "x", "remove_filters": [1, {"a": 1}]}, 422),
        ({"text": "x"}, 200),
        ({"text": "x", "remove_filters": []}, 200),
    ],
    ids=["str", "singular-name", "non-str-items", "absent", "empty-list"],
)
def test_fix008_a_json_shape(
    body: dict[str, Any],
    code: int,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[FIX008-A-json-shape] list[str] only, extra="forbid", default []."""
    classify, search = script_out_of_scope()
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        rec = _Recorder(monkeypatch)
        caplog.set_level(logging.INFO, logger=SERVICE_LOGGER)
        r = client.post("/v1/chat", json=body)
    assert r.status_code == code, r.text
    if code == 422:
        assert rec.entries == []
    else:
        assert len(rec.entries) == 1
        assert not _removal_records(caplog)


def test_fix008_a_json_empty(
    clarify_both: tuple[TestClient, FakeLLMClient],
    session_store: MemorySessionStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX008-A-json-empty] "" text + remove_filters → 400; stored applied unchanged."""
    client, _search = clarify_both
    rec = _Recorder(monkeypatch)
    r = client.post("/v1/chat", json={"text": "", "remove_filters": ["brand"]})
    assert r.status_code == 400
    assert rec.entries == []
    assert _stored(session_store, client).applied == BOTH


# --- A: service ------------------------------------------------------------------


def test_fix008_a_service(
    stub_catalog: StubCatalog,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[FIX008-A-service] ChatService.handle(remove_filters=…) directly."""
    classify, search = script_clarify_then_refines(stub_catalog, BOTH, [PRICE])
    rt = make_runtime(classify=classify, search=search, traces_dir=traces_dir)
    service = ChatService(runtime=rt, store=session_store, web_config=web_config)
    cid = "conv-service-0123456789"
    first = service.handle(WEB_CHANNEL, cid, "процессор Intel до 15000")
    assert first.reply.status == "clarify"
    before = session_store.get_or_create(WEB_CHANNEL, cid).state.model_copy(deep=True)
    assert before.phase == "search" and before.applied == BOTH
    rec = _Recorder(monkeypatch)
    service.handle(WEB_CHANNEL, cid, "дешевле", remove_filters=["brand"])
    entry = rec.last["state"]
    assert entry is not None
    assert rec.last["text"] == "дешевле"
    assert entry.applied == PRICE
    assert entry.count == before.count
    assert entry.options == before.options
    assert entry.ids == before.ids
    assert entry.category == before.category
    contents = _user_contents(search.calls[-1])
    assert any(_current_filters(PRICE) in c for c in contents), contents


# --- A: escaping -----------------------------------------------------------------


def test_fix008_a_escape(
    clarify_both: tuple[TestClient, FakeLLMClient],
    session_store: MemorySessionStore,
) -> None:
    """[FIX008-A-escape] <script> in chip key / value escaped in value=, aria-label=, text."""
    client, _search = clarify_both
    evil_key = "k<script>x</script>"
    state = _stored(session_store, client)
    state.applied = {evil_key: {"$eq": EVIL}}
    page = client.get("/")
    assert page.status_code == 200
    assert "<script>alert" not in page.text
    assert "<script>x</script>" not in page.text
    assert "&lt;script&gt;" in page.text
    toggles = _doc(page.text).toggles()
    assert len(toggles) == 1
    a = toggles[0]["attrs"]
    assert a["value"] == evil_key
    assert a["aria-label"].endswith(EVIL)


# --- B: category label -------------------------------------------------------------


def _json_turn(
    script: tuple[FakeLLMClient, FakeLLMClient],
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    text: str,
) -> dict[str, Any]:
    classify, search = script
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        r = client.post("/v1/chat", json={"text": text})
    assert r.status_code == 200
    payload: dict[str, Any] = r.json()
    return payload


@pytest.mark.parametrize(
    ("kind", "slug", "status", "reason"),
    [("too_many", "cpu", "clarify", "too_many"), ("results", "gpu", "results", None)],
)
def test_fix008_b_web(
    kind: str,
    slug: str,
    status: str,
    reason: str | None,
    stub_catalog: StubCatalog,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    no_price_range: None,
) -> None:
    """[FIX008-B-web] reply.message names the taxonomy label; messages[-1].category_label."""
    script = (
        script_clarify_too_many(stub_catalog)
        if kind == "too_many"
        else script_results(stub_catalog)
    )
    payload = _json_turn(script, traces_dir, session_store, web_config, "запрос")
    label = LABELS[slug]
    reply = payload["reply"]
    assert reply["status"] == status
    assert reply["reason"] == reason
    assert reply["category"] == slug
    assert f"в категории «{label}»" in reply["message"]
    assert f"«{slug}»" not in reply["message"]
    msgs = payload["messages"]
    assert msgs[-1]["role"] == "assistant"
    assert msgs[-1]["category_label"] == label
    assert msgs[-1]["text"] == reply["message"]
    for m in msgs:
        if m["role"] == "user":
            assert m["category_label"] is None


def test_fix008_b_none(
    traces_dir: Path, session_store: MemorySessionStore, web_config: WebConfig
) -> None:
    """[FIX008-B-none] out_of_scope → category_label None, message without category."""
    payload = _json_turn(
        script_out_of_scope(), traces_dir, session_store, web_config, "погода"
    )
    assert payload["reply"]["status"] == "out_of_scope"
    assert payload["messages"][-1]["category_label"] is None
    assert "в категории" not in payload["reply"]["message"]


def test_fix008_b_html(
    stub_catalog: StubCatalog,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    no_price_range: None,
) -> None:
    """[FIX008-B-html] clarify too_many page shows «… в категории «Процессоры» …»."""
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
    assert "Найдено 47 позиций в категории «Процессоры» — слишком много" in page.text


# --- C: app wiring -------------------------------------------------------------------


@pytest.fixture
def restore_root_logging(monkeypatch: pytest.MonkeyPatch) -> Iterator[logging.Logger]:
    root = logging.getLogger()
    level = root.level
    ours = [h for h in root.handlers if h.get_name() == HANDLER_NAME]
    for h in ours:
        root.removeHandler(h)
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    yield root
    for h in [h for h in root.handlers if h.get_name() == HANDLER_NAME]:
        root.removeHandler(h)
    for h in ours:
        root.addHandler(h)
    root.setLevel(level)


def test_fix008_c_app(
    stub_catalog: StubCatalog,
    traces_dir: Path,
    session_store: MemorySessionStore,
    web_config: WebConfig,
    capsys: pytest.CaptureFixture[str],
    restore_root_logging: logging.Logger,
    no_price_range: None,
) -> None:
    """[FIX008-C-app] lifespan installs the console handler; INFO api.* lines on stderr."""
    root = restore_root_logging
    classify, search = script_clarify_then_refines(stub_catalog, BOTH, [PRICE])
    with build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=web_config,
    ) as client:
        named = [h for h in root.handlers if h.get_name() == HANDLER_NAME]
        assert len(named) == 1
        client.post("/v1/chat", json={"text": "процессор Intel до 15000"})
        post = client.post(
            "/", data={"text": "дешевле", "remove_filter": "brand"}, follow_redirects=False
        )
        assert post.status_code == 303
    err = capsys.readouterr().err
    line_re = re.compile(r"^\S+ \S+ INFO api\.\S+: ", re.MULTILINE)
    assert line_re.search(err), err[-2000:]
    assert re.search(r"^\S+ \S+ INFO api\.main: chat app ready", err, re.MULTILINE), err[-2000:]
    assert re.search(
        r"^\S+ \S+ INFO api\.chat_service: remove_filters .*removed=\['brand'\]",
        err,
        re.MULTILINE,
    ), err[-2000:]
