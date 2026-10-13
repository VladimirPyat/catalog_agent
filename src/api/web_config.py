"""Загрузка `config/web.yaml` (TTL сессий, история, панель трассировки, таблица результатов).

Путь к файлу можно переопределить переменной окружения ``WEB_CONFIG_PATH``
(например, ``config/web.prod.yaml`` в контейнере).
"""

from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.yaml_load import load_yaml

WEB_CONFIG_PATH = Path("config/web.yaml")
WEB_CONFIG_ENV = "WEB_CONFIG_PATH"


class WebConfig(BaseModel):
    """Настройки веб-чата и in-memory сессий (без секретов).

    ``price_list_url`` — внешняя ссылка «Прайс» в шапке (только ``http(s)://``;
    пустая строка — ссылка не выводится). Ключи этапа 3.1: дневной лимит
    запросов на IP (``0`` — без лимита), счётчик в шапке, часовой пояс суток
    лимита, длина сообщения, предел уточнений подряд и флаги безопасности.
    """

    model_config = ConfigDict(extra="forbid")

    session_ttl_seconds: int = Field(default=7200, ge=1)
    max_history_messages: int = Field(default=50, ge=1)
    show_trace_panel: bool = True
    host: str = "127.0.0.1"
    port: int = Field(default=8080, ge=1, le=65535)
    results_table_min_count: int = Field(default=5, ge=0)
    results_snapshot_ttl_seconds: int = Field(default=7200, ge=1)
    results_snapshot_max_entries: int = Field(default=64, ge=1)
    results_table_page_size: int = Field(default=20, ge=1)
    results_snapshot_max_rows: int = Field(default=500, ge=1)
    price_list_url: str = ""
    daily_requests_per_ip: int = Field(default=0, ge=0)
    show_quota_counter: bool = False
    quota_timezone: str = "Europe/Moscow"
    max_message_chars: int = Field(default=250, ge=1)
    max_clarify_streak: int = Field(default=4, ge=0)
    cookie_secure: bool = False
    openapi_enabled: bool = True
    json_api_enabled: bool = True

    @field_validator("price_list_url")
    @classmethod
    def _check_price_list_url(cls, value: str) -> str:
        """Пустая строка или внешняя ссылка ``http://`` / ``https://``."""
        if value and not value.startswith(("http://", "https://")):
            raise ValueError(f"price_list_url must start with http:// or https://: {value!r}")
        return value

    @field_validator("quota_timezone")
    @classmethod
    def _check_quota_timezone(cls, value: str) -> str:
        """Имя часового пояса IANA, известное ``zoneinfo``."""
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown quota_timezone: {value!r}") from exc
        return value


def resolve_web_config_path() -> tuple[Path, bool]:
    """Путь к конфигу веб-слоя и признак явного задания через ``WEB_CONFIG_PATH``."""
    raw = os.environ.get(WEB_CONFIG_ENV, "").strip()
    if raw:
        return Path(raw), True
    return WEB_CONFIG_PATH, False


def load_web_config(path: Path | str = WEB_CONFIG_PATH) -> WebConfig:
    """Читает и проверяет `config/web.yaml`."""
    raw = load_yaml(path)
    if not isinstance(raw, dict):
        raise ValueError(f"web config must be a mapping: {path}")
    return WebConfig.model_validate(raw)
