"""Загрузка `config/web.yaml` (TTL сессий, история, панель трассировки, таблица результатов)."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from core.yaml_load import load_yaml

WEB_CONFIG_PATH = Path("config/web.yaml")


class WebConfig(BaseModel):
    """Настройки веб-чата и in-memory сессий (без секретов)."""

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


def load_web_config(path: Path | str = WEB_CONFIG_PATH) -> WebConfig:
    """Читает и проверяет `config/web.yaml`."""
    raw = load_yaml(path)
    if not isinstance(raw, dict):
        raise ValueError(f"web config must be a mapping: {path}")
    return WebConfig.model_validate(raw)
