"""Настройки из окружения (`DATABASE_URL`) и разрешение относительных путей SQLite."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILE = PROJECT_ROOT / ".env"

# Known LLM key env names only — never log values (see also tests/live/conftest.py).
_PROVIDER_KEY_ENVS = (
    "OPENAI_API_KEY",
    "NVIDIA_API_KEY",
    "GEMINI_API_KEY",
    "QWEN_API_KEY",
)


def load_provider_keys_from_dotenv(*, env_file: Path | None = None) -> None:
    """Подставить ключи провайдеров из `.env` в `os.environ`, если файла нет в окружении.

    Читает только известные имена ключей. Значения не логирует. Если файл недоступен
    (нет файла, нет прав, sandbox) — тихо выходит: ключи должны быть в окружении.
    """
    path = env_file if env_file is not None else _ENV_FILE
    try:
        readable = path.is_file() and os.access(path, os.R_OK)
    except OSError:
        return
    if not readable:
        return
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key not in _PROVIDER_KEY_ENVS:
            continue
        value = value.strip().strip("'").strip('"')
        if value and not os.environ.get(key, "").strip():
            os.environ[key] = value


class Settings(BaseSettings):
    """Настройки приложения; значения берутся из переменных окружения и `.env`.

    ``quota_ip_salt`` (``QUOTA_IP_SALT``) — соль для хеша IP в дневном лимите;
    необязательна, значение никогда не логируется.
    """

    database_url: str = "sqlite:///data/db/catalog.db"
    quota_ip_salt: str = ""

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
