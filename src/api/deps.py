"""Сборка runtime приложения: движок БД, таксономия, AgentRuntime, ChatService."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from agent.orchestrator import AgentRuntime, build_runtime
from api.chat_service import ChatService, MemorySessionStore
from api.web_config import WebConfig, load_web_config
from catalog.filters import refresh_filters
from catalog.tools import ToolContext
from db.session import make_engine, make_session_factory

logger = logging.getLogger(__name__)


def build_tool_context(
    *,
    database_url: str | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> tuple[ToolContext, sessionmaker[Session]]:
    """Создать session factory и загрузить таксономию через `refresh_filters`."""
    factory = session_factory or make_session_factory(make_engine(database_url))
    with factory() as session:
        taxonomy = refresh_filters(session)
    return ToolContext(session_factory=factory, taxonomy=taxonomy), factory


def try_build_env_runtime(
    tool_ctx: ToolContext,
    *,
    traces_dir: Path | str | None = None,
) -> AgentRuntime | None:
    """Собрать runtime с клиентами из env; None, если ключей нет."""
    try:
        return build_runtime(
            tool_ctx,
            traces_dir=traces_dir,
            use_env_clients=True,
        )
    except ValueError as exc:
        logger.warning("LLM clients unavailable at startup: %s", exc)
        return None


def make_chat_service(
    runtime: AgentRuntime,
    web_config: WebConfig,
    *,
    session_store: MemorySessionStore | None = None,
    session_factory: Callable[[], Session] | None = None,
) -> ChatService:
    """Создать ChatService с MemorySessionStore."""
    store = session_store or MemorySessionStore(
        ttl_seconds=web_config.session_ttl_seconds,
        max_history_messages=web_config.max_history_messages,
    )
    return ChatService(
        runtime=runtime,
        store=store,
        web_config=web_config,
        session_factory=session_factory or runtime.tool_ctx.session_factory,
    )


def default_web_config() -> WebConfig:
    """Загрузить `config/web.yaml` или значения по умолчанию."""
    try:
        return load_web_config()
    except FileNotFoundError:
        return WebConfig()
