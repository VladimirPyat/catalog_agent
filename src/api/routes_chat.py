"""Маршруты веб-чата: HTML (PRG), JSON twin, hints, traces, results table, health."""

from __future__ import annotations

import math
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field

from api.chat_service import (
    WEB_CHANNEL,
    ChatMessage,
    ChatService,
    ChatTurnResult,
    EmptyTextError,
    SessionBusyError,
)
from api.chat_view import (
    build_applied_filters,
    build_clarify_facets,
    build_selection_status,
    category_label,
    db_price_range,
    format_price_rub,
    load_results_snapshot_rows,
    rows_from_cards,
    rows_from_products,
)
from api.results_store import ResultsSnapshotStore
from api.traces import read_trace_summary
from api.web_config import WebConfig

COOKIE_NAME = "conversation_id"
BUSY_DETAIL = "Сессия занята другим запросом; повторите через минуту."

router = APIRouter()


class ChatRequest(BaseModel):
    """Тело `POST /v1/chat`."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=0)
    remove_filters: list[str] = Field(default_factory=list)


def _web_config(request: Request) -> WebConfig:
    return request.app.state.web_config


def _chat_service(request: Request) -> ChatService:
    return request.app.state.chat_service


def _templates(request: Request) -> Jinja2Templates:
    return request.app.state.templates


def _traces_dir(request: Request) -> Path:
    return Path(request.app.state.traces_dir)


def _results_store(request: Request) -> ResultsSnapshotStore:
    return request.app.state.results_store


def _session_factory(request: Request):
    return request.app.state.session_factory


def _taxonomy(request: Request):
    return request.app.state.runtime.tool_ctx.taxonomy


def _agent_config(request: Request):
    return request.app.state.runtime.config


def _get_or_create_conversation_id(request: Request) -> tuple[str, bool]:
    """Вернуть (conversation_id, created)."""
    raw = request.cookies.get(COOKIE_NAME)
    if raw and raw.strip():
        return raw.strip(), False
    return uuid.uuid4().hex, True


def _set_conversation_cookie(response: Response, conversation_id: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=conversation_id,
        httponly=True,
        samesite="lax",
        path="/",
    )


def _busy_json() -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": BUSY_DETAIL})


def _display_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy cards with ``price_display`` for HTML (do not mutate session)."""
    out: list[dict[str, Any]] = []
    for card in cards:
        row = dict(card)
        row["price_display"] = format_price_rub(card.get("price"))
        out.append(row)
    return out


def _message_for_html(msg: ChatMessage) -> dict[str, Any]:
    data = msg.model_dump()
    data["cards"] = _display_cards(msg.cards)
    return data


def _warrants_results_table(
    *,
    count: int | None,
    shown: int,
    min_count: int,
) -> bool:
    if count is None:
        return False
    return count > min_count or (shown > 0 and shown < count)


def _maybe_store_results_table(
    request: Request,
    conversation_id: str,
    result: ChatTurnResult,
) -> None:
    """Snapshot matching filter set (re-query DB) when ``results`` warrants a table."""
    reply = result.reply
    if reply.status != "results":
        return
    assistant = next(
        (m for m in reversed(result.messages) if m.role == "assistant"),
        None,
    )
    if assistant is None or assistant.status != "results":
        return
    shown = len(assistant.cards) if assistant.cards else len(assistant.products)
    config = _web_config(request)
    if not _warrants_results_table(
        count=assistant.count,
        shown=shown,
        min_count=config.results_table_min_count,
    ):
        return
    assert assistant.count is not None

    state = reply.state if isinstance(reply.state, dict) else {}
    category = reply.category or state.get("category")
    category_str = str(category) if category else None
    applied = state.get("applied") if isinstance(state.get("applied"), dict) else {}
    if not applied and isinstance(reply.applied, dict):
        applied = reply.applied

    rows = load_results_snapshot_rows(
        _session_factory(request),
        category=category_str,
        applied=applied,
        count=assistant.count,
        max_rows=config.results_snapshot_max_rows,
        availability_order=list(_agent_config(request).availability_order),
        fallback_cards=assistant.cards,
        fallback_products=assistant.products,
    )
    if not rows:
        rows = (
            rows_from_cards(assistant.cards)
            if assistant.cards
            else rows_from_products(assistant.products)
        )

    token = _results_store(request).put(
        conversation_id=conversation_id,
        rows=rows,
        count=assistant.count,
        category=category_str,
    )
    _chat_service(request).set_results_token(
        WEB_CHANNEL,
        conversation_id,
        trace_id=assistant.trace_id,
        token=token,
    )


def _build_traces_by_id(
    messages: list[ChatMessage],
    traces_dir: Path,
    *,
    enabled: bool,
) -> dict[str, dict[str, Any]]:
    if not enabled:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for msg in messages:
        if msg.role != "assistant" or not msg.trace_id:
            continue
        if msg.trace_id in out:
            continue
        summary = read_trace_summary(msg.trace_id, traces_dir)
        if summary is not None:
            out[msg.trace_id] = summary
    return out


def _chat_page_context(
    request: Request,
    *,
    conversation_id: str,
    banner: str | None = None,
) -> dict[str, Any]:
    service = _chat_service(request)
    config = _web_config(request)
    messages, hints, state = service.get_session_snapshot(WEB_CHANNEL, conversation_id)

    # HTML newest-first; JSON /v1/chat history stays chronological in the store.
    display_messages = [_message_for_html(m) for m in reversed(messages)]

    traces_by_id = _build_traces_by_id(
        messages,
        _traces_dir(request),
        enabled=config.show_trace_panel,
    )
    clarify_facets = build_clarify_facets(messages)

    tax = _taxonomy(request)
    label = category_label(tax, state.category)
    price_bounds = None
    if state.category:
        price_bounds = db_price_range(
            _session_factory(request),
            state.category,
            state.applied,
        )
    selection_status = build_selection_status(
        state=state,
        messages=messages,
        label=label,
        price_bounds=price_bounds,
    )
    applied_filters = build_applied_filters(tax, state)

    return {
        "request": request,
        "messages": display_messages,
        "hints": hints,
        "banner": banner,
        "show_trace_panel": config.show_trace_panel,
        "traces_by_id": traces_by_id,
        "clarify_facets": clarify_facets,
        "selection_status": selection_status,
        "applied_filters": applied_filters,
        "conversation_id": conversation_id,
    }


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/", response_class=HTMLResponse)
def chat_get(request: Request) -> HTMLResponse:
    conversation_id, created = _get_or_create_conversation_id(request)
    ctx = _chat_page_context(request, conversation_id=conversation_id)
    response = _templates(request).TemplateResponse(
        request, "pages/chat.html", ctx
    )
    if created:
        _set_conversation_cookie(response, conversation_id)
    return response


@router.post("/", response_class=HTMLResponse)
def chat_post(
    request: Request,
    text: str = Form(default=""),
    remove_filter: Annotated[list[str] | None, Form()] = None,
) -> Response:
    conversation_id, _created = _get_or_create_conversation_id(request)
    service = _chat_service(request)
    normalized = (text or "").strip()
    if not normalized:
        ctx = _chat_page_context(
            request,
            conversation_id=conversation_id,
            banner="Введите текст сообщения.",
        )
        response = _templates(request).TemplateResponse(
            request, "pages/chat.html", ctx, status_code=400
        )
        _set_conversation_cookie(response, conversation_id)
        return response
    try:
        result = service.handle(
            WEB_CHANNEL,
            conversation_id,
            normalized,
            remove_filters=remove_filter or [],
        )
        _maybe_store_results_table(request, conversation_id, result)
    except SessionBusyError:
        ctx = _chat_page_context(
            request,
            conversation_id=conversation_id,
            banner=BUSY_DETAIL,
        )
        response = _templates(request).TemplateResponse(
            request, "pages/chat.html", ctx, status_code=503
        )
        _set_conversation_cookie(response, conversation_id)
        return response
    redirect = RedirectResponse(url="/", status_code=303)
    _set_conversation_cookie(redirect, conversation_id)
    return redirect


@router.post("/v1/chat")
def chat_json(request: Request, body: ChatRequest) -> Response:
    conversation_id = request.headers.get("X-Conversation-Id") or None
    created = False
    if not conversation_id:
        conversation_id, created = _get_or_create_conversation_id(request)
    service = _chat_service(request)
    try:
        result = service.handle(
            WEB_CHANNEL,
            conversation_id,
            body.text,
            remove_filters=body.remove_filters,
        )
        _maybe_store_results_table(request, conversation_id, result)
        # Re-read so JSON includes results_token when a snapshot was stored.
        messages = service.get_messages(WEB_CHANNEL, conversation_id)
        payload = result.model_dump()
        payload["messages"] = [m.model_dump() for m in messages]
    except EmptyTextError as exc:
        return JSONResponse(status_code=400, content={"detail": str(exc)})
    except SessionBusyError:
        return _busy_json()
    response = JSONResponse(content=payload)
    if created or COOKIE_NAME not in request.cookies:
        _set_conversation_cookie(response, conversation_id)
    return response


@router.post("/v1/session/reset")
def session_reset(request: Request) -> Response:
    old_id, _ = _get_or_create_conversation_id(request)
    service = _chat_service(request)
    try:
        service.reset(WEB_CHANNEL, old_id)
    except SessionBusyError:
        return _busy_json()
    new_id = uuid.uuid4().hex
    response = JSONResponse(content={"ok": True})
    _set_conversation_cookie(response, new_id)
    return response


@router.post("/session/reset")
def session_reset_html(request: Request) -> Response:
    """HTML «Очистить диалог»: reset + PRG на главную."""
    old_id, _ = _get_or_create_conversation_id(request)
    service = _chat_service(request)
    try:
        service.reset(WEB_CHANNEL, old_id)
    except SessionBusyError:
        ctx = _chat_page_context(
            request,
            conversation_id=old_id,
            banner=BUSY_DETAIL,
        )
        response = _templates(request).TemplateResponse(
            request, "pages/chat.html", ctx, status_code=503
        )
        _set_conversation_cookie(response, old_id)
        return response
    new_id = uuid.uuid4().hex
    redirect = RedirectResponse(url="/", status_code=303)
    _set_conversation_cookie(redirect, new_id)
    return redirect


@router.get("/v1/hints")
def hints(request: Request) -> Response:
    conversation_id, created = _get_or_create_conversation_id(request)
    service = _chat_service(request)
    try:
        payload = service.get_hints(WEB_CHANNEL, conversation_id)
    except SessionBusyError:
        return _busy_json()
    response = JSONResponse(content=payload.model_dump())
    if created:
        _set_conversation_cookie(response, conversation_id)
    return response


@router.get("/v1/traces/{trace_id}")
def get_trace(request: Request, trace_id: str) -> Response:
    summary = read_trace_summary(trace_id, _traces_dir(request))
    if summary is None:
        return JSONResponse(status_code=404, content={"detail": "not found"})
    return JSONResponse(content=summary)


@router.get("/results/{token}", response_class=HTMLResponse)
def results_table(
    request: Request,
    token: str,
    page: int = Query(default=1, ge=1),
) -> Response:
    """Server-rendered result snapshot with simple pagination."""
    store = _results_store(request)
    snap = store.get(token)
    if snap is None:
        return _templates(request).TemplateResponse(
            request,
            "pages/results.html",
            {
                "request": request,
                "missing": True,
                "token": token,
                "rows": [],
                "page": 1,
                "page_count": 0,
                "total_count": 0,
                "category": None,
                "page_size": _web_config(request).results_table_page_size,
            },
            status_code=404,
        )
    page_size = _web_config(request).results_table_page_size
    total_rows = len(snap.rows)
    page_count = max(1, math.ceil(total_rows / page_size)) if total_rows else 1
    page_clamped = min(page, page_count)
    start = (page_clamped - 1) * page_size
    chunk = snap.rows[start : start + page_size]
    return _templates(request).TemplateResponse(
        request,
        "pages/results.html",
        {
            "request": request,
            "missing": False,
            "token": token,
            "rows": chunk,
            "page": page_clamped,
            "page_count": page_count,
            "total_count": snap.count,
            "shown_total": total_rows,
            "category": snap.category,
            "page_size": page_size,
        },
    )
