"""Общие HTTP-помощники маршрутов чата: cookie диалога, доступ к app.state, ответ «занято»,
проверка Origin/Referer для POST и флаг JSON API."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.templating import Jinja2Templates

from api.chat_service import ChatService
from api.results_store import ResultsSnapshotStore
from api.web_config import WebConfig

COOKIE_NAME = "conversation_id"
BUSY_DETAIL = "Сессия занята другим запросом; повторите через минуту."
FOREIGN_ORIGIN_DETAIL = "Запрос с другого сайта отклонён."


def web_config(request: Request) -> WebConfig:
    """Конфиг веб-слоя (`config/web.yaml`) из ``app.state``."""
    return request.app.state.web_config


def chat_service(request: Request) -> ChatService:
    """``ChatService`` приложения из ``app.state``."""
    return request.app.state.chat_service


def templates(request: Request) -> Jinja2Templates:
    """Шаблоны Jinja2 приложения из ``app.state``."""
    return request.app.state.templates


def traces_dir(request: Request) -> Path:
    """Каталог JSONL-трасс агента из ``app.state``."""
    return Path(request.app.state.traces_dir)


def results_store(request: Request) -> ResultsSnapshotStore:
    """Хранилище снимков таблицы результатов из ``app.state``."""
    return request.app.state.results_store


def session_factory(request: Request) -> Any:
    """Фабрика сессий БД из ``app.state``."""
    return request.app.state.session_factory


def taxonomy(request: Request) -> Any:
    """Таксономия каталога из контекста инструментов агента."""
    return request.app.state.runtime.tool_ctx.taxonomy


def agent_config(request: Request) -> Any:
    """Конфиг агента (`config/agent.yaml`, ``AgentConfig``) из runtime."""
    return request.app.state.runtime.config


def client_ip(request: Request) -> str | None:
    """IP клиента (за Caddy — реальный, через ``--proxy-headers`` uvicorn) или ``None``."""
    return request.client.host if request.client else None


def get_or_create_conversation_id(request: Request) -> tuple[str, bool]:
    """Вернуть (conversation_id, created): id из cookie или новый UUID."""
    raw = request.cookies.get(COOKIE_NAME)
    if raw and raw.strip():
        return raw.strip(), False
    return uuid.uuid4().hex, True


def set_conversation_cookie(response: Response, conversation_id: str, *, secure: bool) -> None:
    """Выставить cookie диалога (HttpOnly, SameSite=Lax, Path=/; ``Secure`` по флагу)."""
    response.set_cookie(
        key=COOKIE_NAME,
        value=conversation_id,
        httponly=True,
        samesite="lax",
        path="/",
        secure=secure,
    )


def busy_json() -> JSONResponse:
    """JSON-ответ 503: сессия занята другим запросом."""
    return JSONResponse(status_code=503, content={"detail": BUSY_DETAIL})


def require_json_api(request: Request) -> None:
    """404, если JSON API выключен (``json_api_enabled: false``)."""
    if not web_config(request).json_api_enabled:
        raise HTTPException(status_code=404)


def check_same_origin(request: Request) -> bool:
    """Origin (или Referer) запроса совпадает с ``Host``; без обоих заголовков — ``True``.

    ``Origin: null`` → ``False``. Сравнение host[:port] без учёта регистра.
    """
    host = (request.headers.get("host") or "").strip().lower()
    origin = (request.headers.get("origin") or "").strip()
    if origin:
        if origin.lower() == "null":
            return False
        return bool(host) and urlsplit(origin).netloc.lower() == host
    referer = (request.headers.get("referer") or "").strip()
    if referer:
        return bool(host) and urlsplit(referer).netloc.lower() == host
    return True
