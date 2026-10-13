"""[S31-*] Stage 3.1 web layer: config/flags, security gates, daily quota, loop cap, length cut.

Offline: TestClient + FakeLLM runtime (real orchestrator), stubbed catalog tools,
injected quota clock; DB-dependent helpers are monkeypatched.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError
from tests.unit.agent_testlib import (
    StubCatalog,
    finish_args,
    make_runtime,
    products_found,
    search_found,
    tool_turn,
)
from tests.web.conftest import (
    QuotaClock,
    build_client,
    chain_scripts,
    make_quota,
    script_clarify_empty,
    script_clarify_streak,
    script_clarify_then_results,
    script_clarify_too_many,
    script_error,
    script_out_of_scope,
    script_results,
)

from agent.models import SessionState
from agent.orchestrator import handle_turn
from api.chat_service import WEB_CHANNEL, MemorySessionStore
from api.deps import default_web_config
from api.main import create_app
from api.quota import DailyRequestQuota
from api.results_store import ResultsSnapshotStore
from api.web_config import WebConfig, load_web_config
from llm.fake import FakeLLMClient

ROOT = Path(__file__).resolve().parents[2]
COOKIE = "conversation_id"
SERVICE_LOGGER = "api.chat_service"
FOREIGN = "Запрос с другого сайта отклонён."
QUOTA_TEXT = "Лимит запросов на сегодня исчерпан ({limit})"
COUNTER = "Осталось запросов сегодня: {remaining} из {limit}"
FORCED_RESULTS = "Уточнения не помогли сузить выбор"
FORCED_EMPTY = "Начните, пожалуйста, новый запрос"
Script = tuple[FakeLLMClient, FakeLLMClient]


def cfg(**over: Any) -> WebConfig:
    base: dict[str, Any] = {
        "session_ttl_seconds": 7200,
        "max_history_messages": 50,
        "show_trace_panel": True,
        "host": "127.0.0.1",
        "port": 8080,
        "results_table_min_count": 5,
        "results_snapshot_ttl_seconds": 7200,
        "results_snapshot_max_entries": 64,
        "results_table_page_size": 20,
    }
    base.update(over)
    return WebConfig(**base)


class Recorder:
    """Wrap ``api.chat_service.handle_turn`` (real orchestrator) and record the agent input."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import api.chat_service as cs

        self.texts: list[str] = []
        self.replies: list[Any] = []
        real = cs.handle_turn

        def _rec(text: str, session: SessionState | None, ctx: Any) -> Any:
            self.texts.append(text)
            reply = real(text, session, ctx)
            self.replies.append(reply)
            return reply

        monkeypatch.setattr("api.chat_service.handle_turn", _rec)

    @property
    def calls(self) -> int:
        return len(self.texts)


@pytest.fixture
def rec(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    return Recorder(monkeypatch)


@pytest.fixture
def no_db_view(monkeypatch: pytest.MonkeyPatch) -> None:
    """Page-side DB helpers off (price hint) — the runtime DB is a MagicMock."""
    monkeypatch.setattr("api.chat_view.price_range", lambda *_a, **_k: None)


def _client(
    script: Script,
    *,
    traces_dir: Path,
    session_store: MemorySessionStore,
    config: WebConfig,
    monkeypatch: pytest.MonkeyPatch,
    quota: DailyRequestQuota | None = None,
    client: tuple[str, int] | None = None,
    results_store: ResultsSnapshotStore | None = None,
) -> TestClient:
    classify, search = script
    return build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=config,
        quota=quota,
        monkeypatch=monkeypatch,
        client=client,
        results_store=results_store,
    )


def _stored(store: MemorySessionStore, client: TestClient) -> Any:
    cid = client.cookies.get(COOKIE)
    assert cid
    return store.get_or_create(WEB_CHANNEL, cid)


def _send(client: TestClient, text: str) -> Any:
    return client.post("/", data={"text": text})


def _all_keys(obj: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(str(k))
            out |= _all_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            out |= _all_keys(v)
    return out


def _set_cookies(resp: Any) -> list[str]:
    return [h for h in resp.headers.get_list("set-cookie") if h.startswith(f"{COOKIE}=")]


# =========================================================================
# A — config, flags, security
# =========================================================================


def test_cfg_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[S31-cfg-path]"""
    custom = tmp_path / "web.custom.yaml"
    custom.write_text("daily_requests_per_ip: 7\nmax_message_chars: 99\n", encoding="utf-8")
    monkeypatch.setenv("WEB_CONFIG_PATH", str(custom))
    loaded = default_web_config()
    assert loaded.daily_requests_per_ip == 7
    assert loaded.max_message_chars == 99

    monkeypatch.setenv("WEB_CONFIG_PATH", str(tmp_path / "absent.yaml"))
    with pytest.raises(FileNotFoundError):
        default_web_config()

    monkeypatch.setenv("WEB_CONFIG_PATH", "config/web.prod.yaml")  # relative → project root
    assert default_web_config().daily_requests_per_ip == 20

    monkeypatch.delenv("WEB_CONFIG_PATH", raising=False)
    assert default_web_config() == load_web_config(ROOT / "config" / "web.yaml")
    monkeypatch.setenv("WEB_CONFIG_PATH", "   ")
    assert default_web_config() == load_web_config(ROOT / "config" / "web.yaml")


def test_cfg_prod() -> None:
    """[S31-cfg-prod]"""
    prod = load_web_config("config/web.prod.yaml")
    assert prod.daily_requests_per_ip == 20
    assert prod.show_quota_counter is True
    assert prod.show_trace_panel is False
    assert prod.openapi_enabled is False
    assert prod.json_api_enabled is False
    assert prod.max_message_chars == 250
    assert prod.max_clarify_streak == 4
    assert prod.quota_timezone == "Europe/Moscow"
    dev = load_web_config("config/web.yaml")
    assert dev.daily_requests_per_ip == 0
    assert dev.openapi_enabled is True
    assert dev.json_api_enabled is True


@pytest.mark.parametrize(
    "bad",
    [
        {"quota_timezone": "Mars/Olympus"},
        {"quota_timezone": ""},
        {"daily_requests_per_ip": -1},
        {"max_clarify_streak": -1},
        {"max_message_chars": 0},
        {"unknown_key": 1},
    ],
)
def test_cfg_validate(bad: dict[str, Any]) -> None:
    """[S31-cfg-validate]"""
    with pytest.raises(ValidationError):
        WebConfig.model_validate(bad)


@pytest.mark.parametrize("enabled", [False, True])
def test_openapi(
    enabled: bool,
    traces_dir: Path,
    session_store: MemorySessionStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[S31-openapi]"""
    client = _client(
        (FakeLLMClient(), FakeLLMClient()),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(openapi_enabled=enabled),
        monkeypatch=monkeypatch,
    )
    with client:
        codes = [client.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")]
    assert codes == ([200, 200, 200] if enabled else [404, 404, 404])


def test_json_off(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-json-off]"""
    client = _client(
        script_out_of_scope(),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(json_api_enabled=False),
        monkeypatch=monkeypatch,
    )
    with client:
        assert client.post("/v1/chat", json={"text": "привет"}).status_code == 404
        assert client.post("/v1/session/reset").status_code == 404
        assert client.get("/v1/hints").status_code == 404
        assert rec.calls == 0
        assert client.get("/health").status_code == 200
        r = _send(client, "погода в Москве")
        assert r.status_code == 200
    assert rec.calls == 1


def _results_trace_id(
    show: bool,
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[int, str]:
    client = _client(
        script_results(stub),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(show_trace_panel=show),
        monkeypatch=monkeypatch,
    )
    with client:
        r = client.post("/v1/chat", json={"text": "видеокарта AMD"})
        assert r.status_code == 200
        trace_id = r.json()["reply"]["trace_id"]
        code = client.get(f"/v1/traces/{trace_id}").status_code
        page = client.get("/").text
    return code, page


@pytest.mark.parametrize("show", [False, True])
def test_trace_gate(
    show: bool,
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    no_db_view: None,
) -> None:
    """[S31-trace-gate]"""
    code, page = _results_trace_id(show, traces_dir, session_store, stub_catalog, monkeypatch)
    assert any(traces_dir.glob("*.jsonl"))
    if show:
        assert code == 200
        assert '<details class="trace">' in page
    else:
        assert code == 404
        assert '<details class="trace">' not in page
        assert "Трассировка" not in page


def test_results_owner(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    no_db_view: None,
) -> None:
    """[S31-results-owner] snapshot visible only with the owner's cookie."""
    ids = list(range(1, 26))

    def _find(_s: Any, _c: str, _f: Any, *, availability_order: list[str], limit: int) -> tuple[int, list[int]]:
        return 8, ids[:limit]

    def _cards(_factory: Any, wanted: list[int]) -> list[dict[str, Any]]:
        return [
            {"id": i, "name": f"Карта {i}", "price": "1000.00", "availability": "в наличии",
             "model_code": f"M{i}", "attributes": {}}
            for i in wanted
        ]

    monkeypatch.setattr("api.chat_view.find_product_ids", _find)
    monkeypatch.setattr("api.chat_view.load_cards", _cards)
    store = ResultsSnapshotStore(ttl_seconds=7200, max_entries=8)
    classify, search = script_results(stub_catalog, ids=[11, 12, 13, 14, 15], count=8)
    client_a = build_client(
        classify=classify,
        search=search,
        traces_dir=traces_dir,
        session_store=session_store,
        web_config=cfg(),
        results_store=store,
    )
    with client_a:
        r = client_a.post("/v1/chat", json={"text": "видеокарта RTX"})
        token = next(m["results_token"] for m in r.json()["messages"] if m.get("results_token"))
        client_b = TestClient(client_a.app)
        b = client_b.get(f"/results/{token}")
        assert b.status_code == 404 and "Результаты недоступны" in b.text
        assert "Карта 1" not in b.text
        forged = TestClient(client_a.app, cookies={COOKIE: "not-the-owner"})
        assert forged.get(f"/results/{token}").status_code == 404
        anon = TestClient(client_a.app).get(f"/results/{token}")
        assert anon.status_code == 404
        a = client_a.get(f"/results/{token}")
        assert a.status_code == 200 and "Карта 1" in a.text


@pytest.mark.parametrize("secure", [True, False])
def test_cookie_secure(
    secure: bool,
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    no_db_view: None,
) -> None:
    """[S31-cookie-secure] every conversation_id cookie has/lacks Secure; HttpOnly + Lax always."""
    script = chain_scripts(script_out_of_scope(), script_out_of_scope())
    config = cfg(cookie_secure=secure)
    responses = []
    for path_case in ("get", "post", "reset", "json"):
        client = _client(
            script if path_case == "get" else chain_scripts(script_out_of_scope()),
            traces_dir=traces_dir,
            session_store=session_store,
            config=config,
            monkeypatch=monkeypatch,
        )
        with client:
            if path_case == "get":
                responses.append(client.get("/"))
            elif path_case == "post":
                responses.append(client.post("/", data={"text": "погода"}, follow_redirects=False))
            elif path_case == "reset":
                responses.append(client.post("/session/reset", follow_redirects=False))
            else:
                responses.append(client.post("/v1/chat", json={"text": "погода"}))
    for resp in responses:
        cookies = _set_cookies(resp)
        assert cookies, resp.request.url
        for header in cookies:
            low = header.lower()
            assert "httponly" in low
            assert "samesite=lax" in low
            assert ("; secure" in low) is secure, header


ORIGIN_CASES: list[tuple[str, dict[str, str], bool]] = [
    ("foreign-origin", {"Origin": "http://evil.example"}, False),
    ("null-origin", {"Origin": "null"}, False),
    ("foreign-referer", {"Referer": "http://evil.example/x"}, False),
    ("foreign-port", {"Origin": "http://testserver:8081"}, False),
    ("same-origin", {"Origin": "http://testserver"}, True),
    ("same-referer", {"Referer": "http://testserver/"}, True),
    ("same-origin-case", {"Origin": "HTTP://TestServer"}, True),
    ("no-headers", {}, True),
]


@pytest.mark.parametrize(("case", "headers", "allowed"), ORIGIN_CASES, ids=[c[0] for c in ORIGIN_CASES])
@pytest.mark.parametrize("path", ["/", "/session/reset", "/v1/chat", "/v1/session/reset"])
def test_origin(
    path: str,
    case: str,
    headers: dict[str, str],
    allowed: bool,
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-origin]"""
    client = _client(
        script_out_of_scope(),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(),
        monkeypatch=monkeypatch,
    )
    with client:
        if path == "/v1/chat":
            r = client.post(path, json={"text": "погода"}, headers=headers)
        elif path == "/":
            r = client.post(path, data={"text": "погода"}, headers=headers, follow_redirects=False)
        else:
            r = client.post(path, headers=headers, follow_redirects=False)
    if allowed:
        assert r.status_code in (200, 303), (case, r.status_code, r.text[:200])
        if "reset" not in path:
            assert rec.calls == 1
    else:
        assert r.status_code == 403, (case, r.status_code)
        assert rec.calls == 0
        if path.startswith("/v1/"):
            assert r.json() == {"detail": FOREIGN}
        else:
            assert r.text == FOREIGN
            assert "text/plain" in r.headers["content-type"]
        assert not _set_cookies(r)


def test_origin_get(
    traces_dir: Path,
    session_store: MemorySessionStore,
    monkeypatch: pytest.MonkeyPatch,
    no_db_view: None,
) -> None:
    """[S31-origin-get]"""
    client = _client(
        (FakeLLMClient(), FakeLLMClient()),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(),
        monkeypatch=monkeypatch,
    )
    with client:
        assert client.get("/", headers={"Origin": "http://evil.example"}).status_code == 200
        assert client.get("/health", headers={"Origin": "null"}).status_code == 200


def test_origin_reset_keeps_session(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    no_db_view: None,
) -> None:
    """Extra: a foreign reset is rejected before the session is touched."""
    client = _client(
        script_out_of_scope(),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(),
        monkeypatch=monkeypatch,
    )
    with client:
        _send(client, "погода")
        cid = client.cookies.get(COOKIE)
        r = client.post("/session/reset", headers={"Origin": "http://evil.example"})
        assert r.status_code == 403
        assert client.cookies.get(COOKIE) == cid
        assert len(session_store.get_or_create(WEB_CHANNEL, cid).messages) == 2


def test_traces_dir(tmp_path: Path, traces_dir: Path) -> None:
    """[S31-traces-dir] unusable traces dir → RuntimeError naming it at startup."""
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("x", encoding="utf-8")
    bad = blocker / "traces"
    rt = make_runtime(classify=FakeLLMClient(), search=FakeLLMClient(), traces_dir=traces_dir)
    app = create_app(runtime=rt, web_config=cfg(), traces_dir=bad)
    with pytest.raises(RuntimeError) as exc, TestClient(app):
        pass
    assert str(bad) in str(exc.value)


def test_traces_dir_readonly(tmp_path: Path, traces_dir: Path) -> None:
    """[S31-traces-dir] chmod 0o500 variant (meaningless as root)."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("running as root: chmod does not block writes")
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        rt = make_runtime(classify=FakeLLMClient(), search=FakeLLMClient(), traces_dir=traces_dir)
        app = create_app(runtime=rt, web_config=cfg(), traces_dir=ro)
        with pytest.raises(RuntimeError) as exc, TestClient(app):
            pass
        assert str(ro) in str(exc.value)
    finally:
        ro.chmod(0o700)


# =========================================================================
# B — quota (HTTP)
# =========================================================================


def _quota_client(
    script: Script,
    limit: int,
    *,
    traces_dir: Path,
    session_store: MemorySessionStore,
    monkeypatch: pytest.MonkeyPatch,
    counter: bool = True,
    clock: QuotaClock | None = None,
    **over: Any,
) -> tuple[TestClient, DailyRequestQuota]:
    quota = make_quota(limit, clock)
    config = cfg(daily_requests_per_ip=limit, show_quota_counter=counter, **over)
    client = _client(
        script,
        traces_dir=traces_dir,
        session_store=session_store,
        config=config,
        monkeypatch=monkeypatch,
        quota=quota,
    )
    return client, quota


def test_q_results(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-q-results]"""
    script = chain_scripts(
        script_results(stub_catalog, category="gpu"),
        script_results(stub_catalog, category="cpu", ids=[3, 4]),
    )
    client, _q = _quota_client(
        script, 2, traces_dir=traces_dir, session_store=session_store, monkeypatch=monkeypatch
    )
    with client:
        assert _send(client, "видеокарта AMD").status_code == 200
        assert _send(client, "процессор AMD").status_code == 200
        before = list(_stored(session_store, client).messages)
        r = _send(client, "материнская плата")
        assert r.status_code == 429
        assert QUOTA_TEXT.format(limit=2) in r.text
        assert rec.calls == 2
        assert _stored(session_store, client).messages == before
        assert "материнская плата" not in client.get("/").text


def test_q_clarify_free(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-q-clarify-free] clarify → answer → results is one request."""
    script = chain_scripts(
        script_clarify_then_results(stub_catalog, count=3, ids=[11, 12, 13]),
        script_results(stub_catalog, category="gpu"),
    )
    client, quota = _quota_client(
        script, 2, traces_dir=traces_dir, session_store=session_store, monkeypatch=monkeypatch
    )
    with client:
        assert _send(client, "процессор").status_code == 200
        assert rec.replies[-1].status == "clarify"
        assert quota.remaining("testclient") == (1, 2)
        assert _send(client, "AMD").status_code == 200
        assert rec.replies[-1].status == "results"
        assert quota.remaining("testclient") == (1, 2)
        assert _send(client, "видеокарта AMD").status_code == 200
        assert quota.remaining("testclient") == (0, 2)
        r = _send(client, "ещё запрос")
        assert r.status_code == 429
    assert rec.calls == 3


def test_q_empty_closes(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-q-empty-closes]"""
    client, _q = _quota_client(
        script_clarify_empty(stub_catalog),
        1,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    with client:
        assert _send(client, "видеокарта AMD").status_code == 200
        assert (rec.replies[-1].status, rec.replies[-1].reason) == ("clarify", "empty")
        assert _send(client, "тогда NVIDIA").status_code == 429
    assert rec.calls == 1


def test_q_refusal(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-q-refusal]"""
    client, _q = _quota_client(
        chain_scripts(script_out_of_scope(), script_out_of_scope()),
        2,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    with client:
        assert _send(client, "погода").status_code == 200
        assert _send(client, "анекдот").status_code == 200
        assert _send(client, "ещё").status_code == 429
    assert rec.calls == 2


def test_q_error(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-q-error] error + retry cost one unit."""
    client, quota = _quota_client(
        chain_scripts(script_error(), script_results(stub_catalog)),
        1,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    with client:
        assert _send(client, "видеокарта AMD").status_code == 200
        assert rec.replies[-1].status == "error"
        assert quota.remaining("testclient") == (0, 1)
        assert _send(client, "видеокарта AMD").status_code == 200
        assert rec.replies[-1].status == "results"
        assert _send(client, "ещё").status_code == 429
    assert rec.calls == 2


def test_q_open_at_zero(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-q-open-at-zero]"""
    client, quota = _quota_client(
        script_clarify_then_results(stub_catalog, count=3, ids=[11, 12, 13]),
        1,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    with client:
        assert _send(client, "процессор").status_code == 200
        assert quota.remaining("testclient") == (0, 1)
        assert COUNTER.format(remaining=0, limit=1) in client.get("/").text
        r = _send(client, "AMD")
        assert r.status_code == 200
        assert rec.replies[-1].status == "results"


def test_q_whitespace(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-q-whitespace]"""
    client, quota = _quota_client(
        script_results(stub_catalog),
        1,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    with client:
        r = client.post("/v1/chat", json={"text": "   "})
        assert r.status_code == 200
        assert r.json()["reply"]["status"] == "bad_input"
        assert quota.remaining("testclient") == (1, 1)
        r = client.post("/v1/chat", json={"text": "видеокарта AMD"})
        assert r.status_code == 200
        assert r.json()["reply"]["status"] == "results"
        assert quota.remaining("testclient") == (0, 1)
        # HTML blank → 400 banner, never charged
        assert _send(client, "   ").status_code == 400


def test_q_reset(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-q-reset] reset closes the open request; next message is charged."""
    client, _q = _quota_client(
        script_clarify_too_many(stub_catalog),
        1,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    with client:
        assert _send(client, "процессор").status_code == 200
        assert rec.replies[-1].status == "clarify"
        assert client.post("/session/reset").status_code == 200
        assert _send(client, "Intel").status_code == 429
    assert rec.calls == 1


def test_q_reject_keeps_filters(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """Coder deviation: a 429 turn leaves the stored filters intact (removals rolled back)."""
    client, _q = _quota_client(
        script_clarify_empty(stub_catalog),
        1,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    with client:
        assert _send(client, "видеокарта AMD").status_code == 200
        stored = _stored(session_store, client)
        assert stored.state.phase == "search"
        assert stored.state.applied == {"brand": {"$eq": "AMD"}}
        assert stored.request_open is False
        r = client.post("/", data={"text": "без бренда", "remove_filter": "brand"})
        assert r.status_code == 429
        assert _stored(session_store, client).state.applied == {"brand": {"$eq": "AMD"}}
    assert rec.calls == 1


def test_q_json(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-q-json]"""
    client, _q = _quota_client(
        script_results(stub_catalog),
        1,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    with client:
        ok = client.post("/v1/chat", json={"text": "видеокарта AMD"})
        assert ok.status_code == 200
        assert not any("quota" in k.lower() for k in _all_keys(ok.json()))
        hints = client.get("/v1/hints").json()
        assert not any("quota" in k.lower() for k in _all_keys(hints))
        r = client.post("/v1/chat", json={"text": "процессор"})
        assert r.status_code == 429
        assert r.json() == {"detail": "Лимит запросов на сегодня исчерпан (1). Попробуйте завтра."}
    assert rec.calls == 1


def test_q_ip(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-q-ip] independent counters per client address."""
    script = chain_scripts(
        script_results(stub_catalog, category="gpu"),
        script_results(stub_catalog, category="cpu"),
    )
    client_a, quota = _quota_client(
        script, 1, traces_dir=traces_dir, session_store=session_store, monkeypatch=monkeypatch
    )
    app = client_a.app
    a = TestClient(app, client=("198.51.100.1", 1111))
    b = TestClient(app, client=("198.51.100.2", 2222))
    with a:
        assert _send(a, "видеокарта AMD").status_code == 200
        assert _send(a, "ещё").status_code == 429
        assert COUNTER.format(remaining=1, limit=1) in b.get("/").text
        assert _send(b, "процессор AMD").status_code == 200
        assert _send(b, "ещё").status_code == 429
    assert quota.remaining("198.51.100.1") == (0, 1)
    assert quota.remaining("198.51.100.2") == (0, 1)
    assert quota.remaining("198.51.100.3") == (1, 1)
    assert rec.calls == 2


def test_q_counter(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    no_db_view: None,
) -> None:
    """[S31-q-counter]"""
    client, _q = _quota_client(
        script_results(stub_catalog),
        2,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    with client:
        assert COUNTER.format(remaining=2, limit=2) in client.get("/").text
        page = _send(client, "видеокарта AMD")
        assert COUNTER.format(remaining=1, limit=2) in page.text
        assert 'class="site-header__quota"' in page.text
        res = client.get("/results/does-not-exist")
        assert res.status_code == 404
        assert "site-header__quota" not in res.text


@pytest.mark.parametrize(("limit", "counter"), [(2, False), (0, True)])
def test_q_counter_hidden(
    limit: int,
    counter: bool,
    traces_dir: Path,
    session_store: MemorySessionStore,
    monkeypatch: pytest.MonkeyPatch,
    no_db_view: None,
) -> None:
    """[S31-q-counter] counter off or limit 0 → no counter."""
    client, _q = _quota_client(
        (FakeLLMClient(), FakeLLMClient()),
        limit,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
        counter=counter,
    )
    with client:
        page = client.get("/").text
    assert "site-header__quota" not in page
    assert "Осталось запросов" not in page


def test_q_counter_results_page(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    no_db_view: None,
) -> None:
    """[S31-q-counter] a real results table page shows no counter."""
    monkeypatch.setattr(
        "api.chat_view.find_product_ids",
        lambda *_a, limit, **_k: (8, list(range(1, 9))[:limit]),
    )
    monkeypatch.setattr(
        "api.chat_view.load_cards",
        lambda _f, ids: [
            {"id": i, "name": f"Карта {i}", "price": "1000.00", "availability": "в наличии",
             "model_code": f"M{i}", "attributes": {}}
            for i in ids
        ],
    )
    client, _q = _quota_client(
        script_results(stub_catalog, ids=[11, 12, 13, 14, 15], count=8),
        2,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    with client:
        r = client.post("/v1/chat", json={"text": "видеокарта"})
        token = next(m["results_token"] for m in r.json()["messages"] if m.get("results_token"))
        table = client.get(f"/results/{token}")
    assert table.status_code == 200 and "Карта 1" in table.text
    assert "site-header__quota" not in table.text


@pytest.mark.parametrize("env_salt", [None, "", "x-env-salt-7f3a"])
def test_q_salt(
    env_salt: str | None,
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    no_db_view: None,
) -> None:
    """[S31-q-salt] optional QUOTA_IP_SALT: app starts, quota works, salt never logged."""
    from core.settings import get_settings

    generated = "c0ffee" * 10 + "abcd"
    monkeypatch.setattr("api.deps.secrets.token_hex", lambda _n=32: generated)
    if env_salt is None:
        monkeypatch.delenv("QUOTA_IP_SALT", raising=False)
    else:
        monkeypatch.setenv("QUOTA_IP_SALT", env_salt)
    get_settings.cache_clear()
    try:
        classify, search = script_results(stub_catalog)
        client = build_client(
            classify=classify,
            search=search,
            traces_dir=traces_dir,
            session_store=session_store,
            web_config=cfg(daily_requests_per_ip=2, show_quota_counter=True),
        )
        caplog.set_level(logging.DEBUG)
        with client:
            assert COUNTER.format(remaining=2, limit=2) in client.get("/").text
            page = _send(client, "видеокарта AMD")
            assert page.status_code == 200
            assert COUNTER.format(remaining=1, limit=2) in page.text
    finally:
        get_settings.cache_clear()
    messages = [r.getMessage() for r in caplog.records]
    source = "from env" if env_salt else "generated"
    assert f"quota salt: {source}" in messages
    blob = "\n".join(messages) + "\n".join(str(r.args) for r in caplog.records)
    assert generated not in blob
    if env_salt:
        assert env_salt not in blob


def test_q_log(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    no_db_view: None,
) -> None:
    """[S31-q-log] no raw client IP and no HMAC key in any log record."""
    ip = "198.51.100.77"
    quota = make_quota(1)
    client = _client(
        chain_scripts(script_clarify_then_results(stub_catalog, count=3, ids=[1, 2, 3])),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(daily_requests_per_ip=1, show_quota_counter=True),
        monkeypatch=monkeypatch,
        quota=quota,
        client=(ip, 4321),
    )
    caplog.set_level(logging.DEBUG)
    with client:
        _send(client, "процессор")
        _send(client, "AMD")
        _send(client, "ещё")
        client.post("/v1/chat", json={"text": "ещё"})
    key = quota.client_key(ip)
    for r in caplog.records:
        text = r.getMessage() + str(r.args)
        assert ip not in text, text
        assert key not in text, text


# =========================================================================
# B — loop cap
# =========================================================================

CATS4 = ["cpu", "gpu", "ram", "storage"]


class FindSpy:
    def __init__(self, total: int, ids: list[int], exc: Exception | None = None) -> None:
        self.total, self.ids, self.exc = total, ids, exc
        self.calls: list[dict[str, Any]] = []

    def __call__(self, _session: Any, category: str, filters: Any, **kwargs: Any) -> tuple[int, list[int]]:
        self.calls.append({"category": category, "filters": filters, **kwargs})
        if self.exc is not None:
            raise self.exc
        return self.total, self.ids


def _cards_for(ids: Any, *_a: Any) -> list[dict[str, Any]]:
    return [
        {"id": i, "name": f"Товар {i}", "price": "1000.00", "availability": "в наличии",
         "model_code": f"M{i}", "attributes": {}}
        for i in ids
    ]


@pytest.fixture
def cards_patch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.chat_service.enrich_cards", lambda _f, ids: _cards_for(ids))


def test_cap_forced_results(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
    cards_patch: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[S31-cap-forced-results] + [S31-cap-log]"""
    spy = FindSpy(3, [9, 7, 8])
    monkeypatch.setattr("api.chat_service.find_product_ids", spy)
    script = chain_scripts(
        script_clarify_streak(stub_catalog, CATS4),
        script_clarify_streak(stub_catalog, ["cpu", "gpu", "ram"]),
    )
    client, quota = _quota_client(
        script, 10, traces_dir=traces_dir, session_store=session_store, monkeypatch=monkeypatch
    )
    caplog.set_level(logging.INFO)
    with client:
        for i, text in enumerate(["процессор", "видеокарта", "память", "накопитель"]):
            r = client.post("/v1/chat", json={"text": text})
            assert r.status_code == 200
            if i < 3:
                assert r.json()["reply"]["status"] == "clarify"
                assert r.json()["reply"]["reason"] == "too_many"
        reply = r.json()["reply"]
        assert reply["status"] == "results" and reply["reason"] == "forced"
        assert FORCED_RESULTS in reply["message"]
        assert "Накопители" in reply["message"]
        assert reply["products"] == [{"id": 9}, {"id": 7}, {"id": 8}]
        assert reply["count"] == 3
        assert reply["trace_id"] == rec.replies[-1].trace_id
        assert spy.calls and spy.calls[0]["category"] == "storage"
        assert spy.calls[0]["filters"] == {"brand": {"$eq": "Intel"}}
        stored = _stored(session_store, client)
        assert stored.state.phase == "classify"
        assert stored.state.category == "storage"
        assert stored.state.ids == [9, 7, 8]
        assert stored.clarify_streak == 0
        assert stored.request_open is False
        assert quota.remaining("testclient") == (9, 10)
        page = client.get("/").text
        assert FORCED_RESULTS in page
        assert "Товар 9" in page and "Товар 8" in page
        # next message is a new request; streak restarted (3 more clarify → not forced)
        for text in ["процессор", "видеокарта", "память"]:
            r = client.post("/v1/chat", json={"text": text})
            assert r.json()["reply"]["status"] == "clarify"
            assert r.json()["reply"]["reason"] == "too_many"
        assert quota.remaining("testclient") == (8, 10)
    forced_logs = [r for r in caplog.records if r.getMessage().startswith("loop_cap forced")]
    assert len(forced_logs) == 1
    rec_log = forced_logs[0]
    assert rec_log.levelno == logging.INFO
    conv = rec_log.getMessage().split("conv=", 1)[1].split()[0]
    assert 0 < len(conv) <= 8
    assert "Intel" not in rec_log.getMessage()
    assert "$eq" not in rec_log.getMessage()


def test_cap_forced_table(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    no_db_view: None,
    cards_patch: None,
) -> None:
    """[S31-cap-forced-results] forced results follow the normal card cap + results table path."""
    ids = list(range(101, 121))
    monkeypatch.setattr("api.chat_service.find_product_ids", FindSpy(30, ids))
    table_spy = FindSpy(30, ids)
    monkeypatch.setattr("api.chat_view.find_product_ids", table_spy)
    monkeypatch.setattr("api.chat_view.load_cards", lambda _f, wanted: _cards_for(wanted))
    store = ResultsSnapshotStore(ttl_seconds=7200, max_entries=8)
    client = _client(
        script_clarify_streak(stub_catalog, CATS4),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(),
        monkeypatch=monkeypatch,
        results_store=store,
    )
    with client:
        for text in ["процессор", "видеокарта", "память", "накопитель"]:
            r = client.post("/v1/chat", json={"text": text})
        body = r.json()
        assert (body["reply"]["status"], body["reply"]["reason"]) == ("results", "forced")
        assert len(body["cards"]) == 10  # runtime max_results
        last = [m for m in body["messages"] if m["role"] == "assistant"][-1]
        token = last["results_token"]
        assert token
        assert table_spy.calls and table_spy.calls[0]["category"] == "storage"
        table = client.get(f"/results/{token}")
        assert table.status_code == 200 and "Товар 101" in table.text
        assert "Открыть все 30" in client.get("/").text


@pytest.mark.parametrize("variant", ["zero_count", "db_error"])
def test_cap_forced_empty(
    variant: str,
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
    cards_patch: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[S31-cap-forced-empty] / [S31-cap-db-error]"""
    exc = OperationalError("x", {}, Exception("db down")) if variant == "db_error" else None
    spy = FindSpy(0, [], exc=exc)
    monkeypatch.setattr("api.chat_service.find_product_ids", spy)
    client, quota = _quota_client(
        script_clarify_streak(stub_catalog, CATS4),
        10,
        traces_dir=traces_dir,
        session_store=session_store,
        monkeypatch=monkeypatch,
    )
    caplog.set_level(logging.INFO)
    with client:
        for text in ["процессор", "видеокарта", "память"]:
            assert _send(client, text).status_code == 200
        r = _send(client, "накопитель")
        assert r.status_code == 200
        reply = rec.replies[-1]
        stored = _stored(session_store, client)
        last = stored.messages[-1]
        assert (last.status, last.reason) == ("clarify", "forced")
        assert FORCED_EMPTY in last.text
        assert FORCED_EMPTY in r.text
        assert last.trace_id == reply.trace_id
        assert stored.state.category is None
        assert stored.state.phase == "classify"
        assert stored.state.applied == {}
        assert stored.request_open is False
        assert quota.remaining("testclient") == (9, 10)
    if variant == "db_error":
        exc_recs = [
            r for r in caplog.records
            if r.name == SERVICE_LOGGER and r.exc_info and "loop_cap query failed" in r.getMessage()
        ]
        assert len(exc_recs) == 1
        assert exc_recs[0].levelno == logging.ERROR


def test_cap_no_category(traces_dir: Path, session_store: MemorySessionStore) -> None:
    """[S31-cap-forced-empty] no category in state → forced clarify (ChatService level)."""
    from agent.models import AgentReply
    from api.chat_service import ChatService, _StoredSession

    rt = make_runtime(classify=FakeLLMClient(), search=FakeLLMClient(), traces_dir=traces_dir)
    svc = ChatService(runtime=rt, store=session_store, web_config=cfg(max_clarify_streak=1))
    stored = _StoredSession(state=SessionState())
    reply = AgentReply(status="clarify", reason="rephrase", message="?", trace_id="t1", state={})
    out = svc._apply_loop_cap(stored, reply, conversation_id="abcdef0123456789")
    assert (out.status, out.reason) == ("clarify", "forced")
    assert FORCED_EMPTY in out.message
    assert out.trace_id == "t1"


def _refine_results(stub: StubCatalog, category: str) -> Script:
    """Refine turn in the current category (session in ``search``): no classify call."""
    applied = {"brand": {"$eq": "AMD"}}
    stub.queue("search_with_filters", search_found(category, 2, applied))
    stub.queue("get_products", products_found(category, [1, 2], applied, count=2))
    search = FakeLLMClient(
        turns=[
            tool_turn(
                ("search_with_filters", {"category": category, "filters": applied}),
                ("get_products", {"category": category, "filters": applied, "limit": 20}),
                ("finish", finish_args(outcome="results")),
            )
        ]
    )
    return FakeLLMClient(turns=[]), search


def _clarify_turns_then(stub: StubCatalog, pattern: list[str]) -> Script:
    """Pattern items: 'c<cat>' clarify too_many, 'r<cat>' refine results in the current category."""
    parts: list[Script] = []
    in_search = False
    for item in pattern:
        kind, cat = item[0], item[1:]
        if kind == "c":
            parts.append(script_clarify_streak(stub, [cat], first_in_search=in_search))
            in_search = True
        else:
            assert in_search
            parts.append(_refine_results(stub, cat))
            in_search = False
    return chain_scripts(*parts)


def test_cap_reset_results(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
    cards_patch: None,
) -> None:
    """[S31-cap-reset-results] clarify, clarify, results, clarify ×3 → never forced."""
    spy = FindSpy(5, [1, 2, 3])
    monkeypatch.setattr("api.chat_service.find_product_ids", spy)
    script = _clarify_turns_then(stub_catalog, ["ccpu", "cgpu", "rgpu", "cram", "cstorage", "ccpu"])
    client = _client(
        script, traces_dir=traces_dir, session_store=session_store, config=cfg(), monkeypatch=monkeypatch
    )
    with client:
        statuses = []
        for text in ["a", "b", "c", "d", "e", "f"]:
            r = client.post("/v1/chat", json={"text": text})
            statuses.append((r.json()["reply"]["status"], r.json()["reply"]["reason"]))
    assert [s for s, _ in statuses] == ["clarify", "clarify", "results", "clarify", "clarify", "clarify"]
    assert all(reason != "forced" for _, reason in statuses)
    assert spy.calls == []


def test_cap_bad_input(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
    cards_patch: None,
) -> None:
    """[S31-cap-bad-input] whitespace does not reset the streak; 5th turn forced."""
    spy = FindSpy(2, [4, 5])
    monkeypatch.setattr("api.chat_service.find_product_ids", spy)
    client = _client(
        script_clarify_streak(stub_catalog, CATS4),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(),
        monkeypatch=monkeypatch,
    )
    with client:
        out = []
        for text in ["процессор", "видеокарта", "память", "   ", "накопитель"]:
            r = client.post("/v1/chat", json={"text": text})
            out.append((r.json()["reply"]["status"], r.json()["reply"]["reason"]))
    assert out[3][0] == "bad_input"
    assert out[:3] == [("clarify", "too_many")] * 3
    assert out[4] == ("results", "forced")


def test_cap_off(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-cap-off]"""
    spy = FindSpy(2, [4, 5])
    monkeypatch.setattr("api.chat_service.find_product_ids", spy)
    cats = ["cpu", "gpu", "ram", "storage", "cpu", "gpu"]
    client = _client(
        script_clarify_streak(stub_catalog, cats),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(max_clarify_streak=0),
        monkeypatch=monkeypatch,
    )
    with client:
        for i in range(6):
            r = client.post("/v1/chat", json={"text": f"запрос {i}"})
            assert (r.json()["reply"]["status"], r.json()["reply"]["reason"]) == ("clarify", "too_many")
    assert spy.calls == []


def test_cap_eval(traces_dir: Path, stub_catalog: StubCatalog) -> None:
    """[S31-cap-eval] orchestrator alone never produces reason=forced."""
    classify, search = script_clarify_streak(stub_catalog, CATS4 + ["cpu"])
    rt = make_runtime(classify=classify, search=search, traces_dir=traces_dir)
    state: SessionState | None = None
    reasons = []
    for i in range(5):
        reply = handle_turn(f"запрос {i}", state, rt)
        state = SessionState.model_validate(reply.state)
        reasons.append((reply.status, reply.reason))
    assert reasons == [("clarify", "too_many")] * 5


# =========================================================================
# B — length
# =========================================================================


def test_len_html(
    traces_dir: Path,
    session_store: MemorySessionStore,
    monkeypatch: pytest.MonkeyPatch,
    no_db_view: None,
) -> None:
    """[S31-len-html]"""
    client = _client(
        (FakeLLMClient(), FakeLLMClient()),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(),
        monkeypatch=monkeypatch,
    )
    with client:
        page = client.get("/").text
    assert 'maxlength="250"' in page
    assert page.count("maxlength=") >= 1


@pytest.mark.parametrize("channel", ["html", "json"])
def test_len_cut(
    channel: str,
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """[S31-len-cut] 400 chars → agent gets exactly the first 250."""
    text = "".join(chr(ord("а") + (i % 32)) for i in range(400))
    client = _client(
        script_out_of_scope(),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(),
        monkeypatch=monkeypatch,
    )
    with client:
        if channel == "html":
            assert _send(client, text).status_code == 200
        else:
            assert client.post("/v1/chat", json={"text": text}).status_code == 200
    assert rec.texts == [text[:250]]
    stored = _stored(session_store, client)
    assert stored.messages[0].text == text[:250]


def test_len_cut_after_strip(
    traces_dir: Path,
    session_store: MemorySessionStore,
    stub_catalog: StubCatalog,
    monkeypatch: pytest.MonkeyPatch,
    rec: Recorder,
    no_db_view: None,
) -> None:
    """Extra: leading spaces do not eat into the 250-char budget."""
    body = "б" * 300
    client = _client(
        script_out_of_scope(),
        traces_dir=traces_dir,
        session_store=session_store,
        config=cfg(),
        monkeypatch=monkeypatch,
    )
    with client:
        client.post("/v1/chat", json={"text": "     " + body})
    assert rec.texts == ["б" * 250]


def test_len_js() -> None:
    """[S31-len-js]"""
    js = (ROOT / "src" / "web" / "static" / "js" / "clarify_compose.js").read_text(encoding="utf-8")
    assert "maxLength" in js
    assert ".slice(0, max)" in js
    # every non-empty programmatic assignment goes through the limiter
    assigns = [
        ln.strip()
        for ln in js.splitlines()
        if re.search(r"textarea\.value\s*=(?!=)", ln) and not re.search(r'=\s*""\s*;', ln)
    ]
    assert assigns and all("slice(0, max)" in ln for ln in assigns), assigns
