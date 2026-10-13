"""[FIX008-C-*] core.log_setup.configure_logging: root console handler at LOG_LEVEL."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from typing import Any

import pytest

from core.log_setup import HANDLER_NAME, configure_logging

UVICORN = ("uvicorn", "uvicorn.error", "uvicorn.access")


@pytest.fixture
def root_logger(monkeypatch: pytest.MonkeyPatch) -> Iterator[logging.Logger]:
    """Snapshot root level + our named handler; restore after the test."""
    root = logging.getLogger()
    level = root.level
    ours = [h for h in root.handlers if h.get_name() == HANDLER_NAME]
    for h in ours:
        root.removeHandler(h)
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    yield root
    for h in [h for h in root.handlers if h.get_name() == HANDLER_NAME]:
        root.removeHandler(h)
    for h in ours:
        root.addHandler(h)
    root.setLevel(level)


def _ours(root: logging.Logger) -> list[logging.Handler]:
    return [h for h in root.handlers if h.get_name() == HANDLER_NAME]


def test_fix008_c_once(root_logger: logging.Logger) -> None:
    """[FIX008-C-once] two calls → exactly one named handler; root INFO."""
    others_before = [h for h in root_logger.handlers if h.get_name() != HANDLER_NAME]
    configure_logging()
    configure_logging()
    assert len(_ours(root_logger)) == 1
    assert root_logger.level == logging.INFO
    others_after = [h for h in root_logger.handlers if h.get_name() != HANDLER_NAME]
    assert others_after == others_before


def test_fix008_c_level_debug(
    root_logger: logging.Logger, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[FIX008-C-level] LOG_LEVEL=DEBUG → DEBUG; a later call re-levels the same handler."""
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    configure_logging()
    assert root_logger.level == logging.DEBUG
    (handler,) = _ours(root_logger)
    assert handler.level in (logging.NOTSET, logging.DEBUG)
    monkeypatch.setenv("LOG_LEVEL", "warning")
    configure_logging()
    assert root_logger.level == logging.WARNING
    assert _ours(root_logger) == [handler]


def test_fix008_c_level_invalid(
    root_logger: logging.Logger,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[FIX008-C-level] LOG_LEVEL=nonsense → INFO + one WARNING record."""
    monkeypatch.setenv("LOG_LEVEL", "nonsense")
    configure_logging()
    assert root_logger.level == logging.INFO
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "nonsense" in warnings[0].getMessage()


def test_fix008_c_level_arg_wins(
    root_logger: logging.Logger, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[FIX008-C-level] explicit argument overrides env."""
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    configure_logging("ERROR")
    assert root_logger.level == logging.ERROR


def _uvicorn_snapshot() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in UVICORN:
        lg = logging.getLogger(name)
        out[name] = (list(lg.handlers), lg.propagate, lg.level)
    return out


def test_fix008_c_uvicorn(root_logger: logging.Logger) -> None:
    """[FIX008-C-uvicorn] uvicorn loggers untouched."""
    before = _uvicorn_snapshot()
    configure_logging()
    configure_logging("DEBUG")
    assert _uvicorn_snapshot() == before


def test_fix008_c_format(
    root_logger: logging.Logger, capsys: pytest.CaptureFixture[str]
) -> None:
    """[FIX008-C-format] `asctime level name: message` on the current stderr."""
    configure_logging()
    capsys.readouterr()
    logging.getLogger("api.x").info("hello")
    logging.getLogger("api.x").debug("hidden-debug")
    err = capsys.readouterr().err
    lines = [ln for ln in err.splitlines() if "api.x" in ln]
    assert len(lines) == 1, err
    assert re.match(r"^\S+ \S+ INFO api\.x: hello$", lines[0]), lines[0]
    assert "hidden-debug" not in err
