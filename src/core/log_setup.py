"""Настройка логов приложения в консоль (stderr) на уровне ``LOG_LEVEL``.

Один именованный обработчик на корневом логгере; повторный вызов только
обновляет уровни. Логгеры uvicorn не трогаются. Файловые логи — позже.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import TextIO

HANDLER_NAME = "catalog_agent.console"
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
DEFAULT_LEVEL = "INFO"
LEVEL_ENV = "LOG_LEVEL"

logger = logging.getLogger(__name__)


class _CurrentStderrHandler(logging.StreamHandler):
    """Пишет в текущий ``sys.stderr`` в момент записи (pytest capture, reload)."""

    def __init__(self, level: int = logging.NOTSET) -> None:
        logging.Handler.__init__(self, level)

    @property
    def stream(self) -> TextIO:
        return sys.stderr

    @stream.setter
    def stream(self, value: TextIO) -> None:
        # The stream is always resolved from sys.stderr at emit time.
        pass


def _resolve_level(level: str | None) -> tuple[int, str | None]:
    """Числовой уровень и исходное имя, если оно оказалось некорректным."""
    raw = level if level is not None else os.environ.get(LEVEL_ENV)
    name = (raw or DEFAULT_LEVEL).strip().upper() or DEFAULT_LEVEL
    value = logging.getLevelName(name)
    if isinstance(value, int):
        return value, None
    return logging.getLevelName(DEFAULT_LEVEL), raw


def configure_logging(level: str | None = None) -> None:
    """Подключить консольный обработчик к корневому логгеру.

    Уровень: аргумент ``level``, иначе переменная окружения ``LOG_LEVEL``,
    иначе ``INFO``; некорректное имя → ``INFO`` и предупреждение в лог.
    Идемпотентно: если обработчик ``HANDLER_NAME`` уже есть, обновляются только
    уровни. Другие обработчики и логгеры uvicorn не меняются.
    """
    numeric, invalid = _resolve_level(level)
    root = logging.getLogger()
    handler = next((h for h in root.handlers if h.get_name() == HANDLER_NAME), None)
    if handler is None:
        handler = _CurrentStderrHandler()
        handler.set_name(HANDLER_NAME)
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        root.addHandler(handler)
    handler.setLevel(numeric)
    root.setLevel(numeric)
    if invalid is not None:
        logger.warning(
            "invalid %s=%r, falling back to %s", LEVEL_ENV, invalid, DEFAULT_LEVEL
        )
