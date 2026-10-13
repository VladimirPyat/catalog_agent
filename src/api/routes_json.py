"""JSON-маршруты: health, ход чата ``/v1/chat``, сброс сессии и подсказки.

``/v1/chat``, ``/v1/session/reset`` и ``/v1/hints`` отвечают 404 при
``json_api_enabled: false``; ``/health`` доступен всегда.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from api.chat_service import WEB_CHANNEL, EmptyTextError, SessionBusyError
from api.http_common import (
    COOKIE_NAME,
    busy_json,
    chat_service,
    client_ip,
    get_or_create_conversation_id,
    require_json_api,
    set_conversation_cookie,
    web_config,
)
from api.quota import QuotaExceededError, quota_exceeded_detail
from api.results_snapshot import maybe_store_results_table

router = APIRouter()


class ChatRequest(BaseModel):
    """Тело `POST /v1/chat`."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=0)
    remove_filters: list[str] = Field(default_factory=list)


@router.get("/health")
def health() -> dict[str, str]:
    """Проверка живости: ``{"status": "ok"}``."""
    return {"status": "ok"}


@router.post("/v1/chat")
def chat_json(request: Request, body: ChatRequest) -> Response:
    """Один ход чата в JSON; id диалога — ``X-Conversation-Id`` или cookie.

    Пустой текст → 400, лимит запросов исчерпан → 429, сессия занята → 503.
    В ответе ``messages`` перечитаны после сохранения снимка, чтобы включить
    ``results_token``.
    """
    require_json_api(request)
    secure = web_config(request).cookie_secure
    conversation_id = request.headers.get("X-Conversation-Id") or None
    created = False
    if not conversation_id:
        conversation_id, created = get_or_create_conversation_id(request)
    service = chat_service(request)
    try:
        result = service.handle(
            WEB_CHANNEL,
            conversation_id,
            body.text,
            remove_filters=body.remove_filters,
            client_ip=client_ip(request),
        )
        maybe_store_results_table(request, conversation_id, result)
        # Re-read so JSON includes results_token when a snapshot was stored.
        messages = service.get_messages(WEB_CHANNEL, conversation_id)
        payload = result.model_dump()
        payload["messages"] = [m.model_dump() for m in messages]
    except EmptyTextError as exc:
        return JSONResponse(status_code=400, content={"detail": str(exc)})
    except QuotaExceededError as exc:
        response = JSONResponse(
            status_code=429, content={"detail": quota_exceeded_detail(exc.limit)}
        )
        if created or COOKIE_NAME not in request.cookies:
            set_conversation_cookie(response, conversation_id, secure=secure)
        return response
    except SessionBusyError:
        return busy_json()
    response = JSONResponse(content=payload)
    if created or COOKIE_NAME not in request.cookies:
        set_conversation_cookie(response, conversation_id, secure=secure)
    return response


@router.post("/v1/session/reset")
def session_reset(request: Request) -> Response:
    """Сбросить сессию и выдать новый id диалога в cookie; ``{"ok": true}``."""
    require_json_api(request)
    old_id, _ = get_or_create_conversation_id(request)
    service = chat_service(request)
    try:
        service.reset(WEB_CHANNEL, old_id)
    except SessionBusyError:
        return busy_json()
    new_id = uuid.uuid4().hex
    response = JSONResponse(content={"ok": True})
    set_conversation_cookie(response, new_id, secure=web_config(request).cookie_secure)
    return response


@router.get("/v1/hints")
def hints(request: Request) -> Response:
    """Подсказки для текущей сессии: ``{categories, filters}``."""
    require_json_api(request)
    conversation_id, created = get_or_create_conversation_id(request)
    service = chat_service(request)
    try:
        payload = service.get_hints(WEB_CHANNEL, conversation_id)
    except SessionBusyError:
        return busy_json()
    response = JSONResponse(content=payload.model_dump())
    if created:
        set_conversation_cookie(
            response, conversation_id, secure=web_config(request).cookie_secure
        )
    return response
