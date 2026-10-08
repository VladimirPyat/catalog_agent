"""Создание движка SQLAlchemy и фабрики сессий."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from core.settings import get_settings, resolve_db_url


def _enable_sqlite_fk(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def make_engine(url: str | None = None) -> Engine:
    """Движок для `url` (по умолчанию `DATABASE_URL`); для SQLite — каталог файла и `foreign_keys=ON`."""
    resolved = resolve_db_url(url if url is not None else get_settings().database_url)
    parsed = make_url(resolved)
    is_sqlite = parsed.get_backend_name() == "sqlite"
    if is_sqlite and parsed.database and parsed.database != ":memory:":
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(resolved)
    if is_sqlite:
        event.listen(engine, "connect", _enable_sqlite_fk)
    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Фабрика сессий без истечения объектов после commit."""
    return sessionmaker(bind=engine, expire_on_commit=False)
