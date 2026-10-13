"""Сборка runtime приложения: движок БД, таксономия, AgentRuntime, ChatService."""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from agent.orchestrator import AgentRuntime, build_runtime
from api.chat_service import ChatService, MemorySessionStore
from api.quota import DailyRequestQuota
from api.web_config import WebConfig, load_web_config, resolve_web_config_path
from catalog.filters import refresh_filters
from catalog.tools import ToolContext
from core.settings import get_settings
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


def resolve_quota_salt() -> tuple[str, str]:
    """Соль лимита и её источник: ``QUOTA_IP_SALT`` (``"env"``) или случайная (``"generated"``).

    Значение соли не логируется; случайная соль живёт до перезапуска процесса
    (счётчики лимита тоже в памяти).
    """
    configured = get_settings().quota_ip_salt.strip()
    if configured:
        return configured, "env"
    return secrets.token_hex(32), "generated"


def make_quota(web_config: WebConfig, *, salt: str) -> DailyRequestQuota:
    """Дневной лимит запросов на IP из ``WebConfig`` (``0`` — выключен)."""
    return DailyRequestQuota(
        limit=web_config.daily_requests_per_ip,
        salt=salt,
        timezone=web_config.quota_timezone,
    )


def make_chat_service(
    runtime: AgentRuntime,
    web_config: WebConfig,
    *,
    session_store: MemorySessionStore | None = None,
    session_factory: Callable[[], Session] | None = None,
    quota_salt: str | None = None,
) -> ChatService:
    """Создать ChatService с MemorySessionStore и дневным лимитом запросов.

    ``quota_salt`` — соль хеша IP; ``None`` → ``resolve_quota_salt()``.
    """
    store = session_store or MemorySessionStore(
        ttl_seconds=web_config.session_ttl_seconds,
        max_history_messages=web_config.max_history_messages,
    )
    salt = quota_salt if quota_salt is not None else resolve_quota_salt()[0]
    return ChatService(
        runtime=runtime,
        store=store,
        web_config=web_config,
        session_factory=session_factory or runtime.tool_ctx.session_factory,
        quota=make_quota(web_config, salt=salt),
    )


def default_web_config() -> WebConfig:
    """Загрузить конфиг веб-слоя.

    Явный ``WEB_CONFIG_PATH`` → этот файл (нет файла — ``FileNotFoundError``);
    без переменной → `config/web.yaml` или значения по умолчанию.
    """
    path, explicit = resolve_web_config_path()
    if explicit:
        return load_web_config(path)
    try:
        return load_web_config(path)
    except FileNotFoundError:
        return WebConfig()
