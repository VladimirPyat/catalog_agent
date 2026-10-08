"""Настройки из окружения (`DATABASE_URL`) и разрешение относительных путей SQLite."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Настройки приложения; значения берутся из переменных окружения и `.env`."""

    database_url: str = "sqlite:///data/db/catalog.db"

    model_config = SettingsConfigDict(
        # The agent sandbox masks .env (unreadable); fall back to env vars and defaults.
        env_file=_ENV_FILE if os.access(_ENV_FILE, os.R_OK) else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Настройки процесса (читаются один раз)."""
    return Settings()


def resolve_db_url(url: str) -> str:
    """Относительный путь `sqlite:///<path>` → абсолютный под корнем проекта.

    `sqlite:////abs/path`, `sqlite://` (память) и не-SQLite URL возвращаются без изменений.
    """
    if not url.startswith("sqlite") or "://" not in url:
        return url
    scheme, rest = url.split("://", 1)
    if not rest.startswith("/"):
        return url
    path = rest[1:]
    if not path or path.startswith("/") or path.startswith(":memory:"):
        return url
    return f"{scheme}:///{(PROJECT_ROOT / path).as_posix()}"
