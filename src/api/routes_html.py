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
    client_ip,
    get_or_create_conversation_id,
    set_conversation_cookie,
    templates,
    web_config,
)
from api.quota import QuotaExceededError, quota_exceeded_detail
from api.results_snapshot import maybe_store_results_table

router = APIRouter()


def _page_with_banner(
    request: Request, conversation_id: str, banner: str, status_code: int
) -> Response:
    """Страница чата с баннером ошибки и cookie диалога (без PRG)."""
    ctx = chat_page_context(request, conversation_id=conversation_id, banner=banner)
    response = templates(request).TemplateResponse(
        request, "pages/chat.html", ctx, status_code=status_code
    )
    set_conversation_cookie(
        response, conversation_id, secure=web_config(request).cookie_secure
    )
    return response


@router.get("/", response_class=HTMLResponse)
def chat_get(request: Request) -> HTMLResponse:
    """Страница чата для диалога из cookie (новый id — с выставлением cookie)."""
    conversation_id, created = get_or_create_conversation_id(request)
    ctx = chat_page_context(request, conversation_id=conversation_id)
    response = templates(request).TemplateResponse(
        request, "pages/chat.html", ctx
    )
    if created:
        set_conversation_cookie(
            response, conversation_id, secure=web_config(request).cookie_secure
        )
    return response


@router.post("/", response_class=HTMLResponse)
def chat_post(
    request: Request,
    text: str = Form(default=""),
    remove_filter: Annotated[list[str] | None, Form()] = None,
) -> Response:
    """Один ход из HTML-формы: 303 на ``/``.

    Пустой текст — 400, лимит запросов исчерпан — 429, сессия занята — 503
    (страница с баннером).
    """
    conversation_id, _created = get_or_create_conversation_id(request)
    service = chat_service(request)
    normalized = (text or "").strip()
    if not normalized:
        return _page_with_banner(
            request, conversation_id, "Введите текст сообщения.", 400
        )
    try:
        result = service.handle(
            WEB_CHANNEL,
            conversation_id,
            normalized,
            remove_filters=remove_filter or [],
            client_ip=client_ip(request),
        )
        maybe_store_results_table(request, conversation_id, result)
    except QuotaExceededError as exc:
        return _page_with_banner(
            request, conversation_id, quota_exceeded_detail(exc.limit), 429
        )
    except SessionBusyError:
        return _page_with_banner(request, conversation_id, BUSY_DETAIL, 503)
    redirect = RedirectResponse(url="/", status_code=303)
    set_conversation_cookie(
        redirect, conversation_id, secure=web_config(request).cookie_secure
    )
    return redirect


@router.post("/session/reset")
def session_reset_html(request: Request) -> Response:
    """HTML «Очистить диалог»: reset + PRG на главную."""
    old_id, _ = get_or_create_conversation_id(request)
    service = chat_service(request)
    try:
        service.reset(WEB_CHANNEL, old_id)
    except SessionBusyError:
        return _page_with_banner(request, old_id, BUSY_DETAIL, 503)
    new_id = uuid.uuid4().hex
    redirect = RedirectResponse(url="/", status_code=303)
    set_conversation_cookie(redirect, new_id, secure=web_config(request).cookie_secure)
    return redirect
