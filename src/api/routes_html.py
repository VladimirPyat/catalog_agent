"""HTML-маршруты чата: страница, отправка сообщения (PRG) и «Очистить диалог»."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from api.chat_page import chat_page_context
from api.chat_service import WEB_CHANNEL, SessionBusyError
from api.http_common import (
    BUSY_DETAIL,
    chat_service,
    get_or_create_conversation_id,
    set_conversation_cookie,
    templates,
)
from api.results_snapshot import maybe_store_results_table

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def chat_get(request: Request) -> HTMLResponse:
    """Страница чата для диалога из cookie (новый id — с выставлением cookie)."""
    conversation_id, created = get_or_create_conversation_id(request)
    ctx = chat_page_context(request, conversation_id=conversation_id)
    response = templates(request).TemplateResponse(
        request, "pages/chat.html", ctx
    )
    if created:
        set_conversation_cookie(response, conversation_id)
    return response


@router.post("/", response_class=HTMLResponse)
def chat_post(
    request: Request,
    text: str = Form(default=""),
    remove_filter: Annotated[list[str] | None, Form()] = None,
) -> Response:
    """Один ход из HTML-формы: 303 на ``/``; пустой текст — 400, сессия занята — 503."""
    conversation_id, _created = get_or_create_conversation_id(request)
    service = chat_service(request)
    normalized = (text or "").strip()
    if not normalized:
        ctx = chat_page_context(
            request,
            conversation_id=conversation_id,
            banner="Введите текст сообщения.",
        )
        response = templates(request).TemplateResponse(
            request, "pages/chat.html", ctx, status_code=400
        )
        set_conversation_cookie(response, conversation_id)
        return response
    try:
        result = service.handle(
            WEB_CHANNEL,
            conversation_id,
            normalized,
            remove_filters=remove_filter or [],
        )
        maybe_store_results_table(request, conversation_id, result)
    except SessionBusyError:
        ctx = chat_page_context(
            request,
            conversation_id=conversation_id,
            banner=BUSY_DETAIL,
        )
        response = templates(request).TemplateResponse(
            request, "pages/chat.html", ctx, status_code=503
        )
        set_conversation_cookie(response, conversation_id)
        return response
    redirect = RedirectResponse(url="/", status_code=303)
    set_conversation_cookie(redirect, conversation_id)
    return redirect


@router.post("/session/reset")
def session_reset_html(request: Request) -> Response:
    """HTML «Очистить диалог»: reset + PRG на главную."""
    old_id, _ = get_or_create_conversation_id(request)
    service = chat_service(request)
    try:
        service.reset(WEB_CHANNEL, old_id)
    except SessionBusyError:
        ctx = chat_page_context(
            request,
            conversation_id=old_id,
            banner=BUSY_DETAIL,
        )
        response = templates(request).TemplateResponse(
            request, "pages/chat.html", ctx, status_code=503
        )
        set_conversation_cookie(response, old_id)
        return response
    new_id = uuid.uuid4().hex
    redirect = RedirectResponse(url="/", status_code=303)
    set_conversation_cookie(redirect, new_id)
    return redirect
