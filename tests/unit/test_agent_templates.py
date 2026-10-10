"""[S2-TPL] Template selection for each public status/reason."""

from __future__ import annotations

import pytest

from agent.models import PublicStatus
from agent.templates import render_message

CASES: list[tuple[PublicStatus, str | None, str]] = [
    ("bad_input", None, "пустой"),
    ("abuse_suspect", None, "Подозрительный"),
    ("out_of_scope", None, "только с подбором"),
    ("category_unsupported", None, "Доступны:"),
    ("multiclass_unsupported", None, "одну категорию"),
    ("clarify", "too_many", "слишком много"),
    ("clarify", "empty", "ничего не найдено"),
    ("clarify", "rephrase", "Переформулируйте"),
    ("results", None, "Найдено"),
    ("error", None, "временно недоступен"),
]


@pytest.mark.parametrize(("status", "reason", "needle"), CASES, ids=[f"{s}:{r}" for s, r, _ in CASES])
def test_render_message_contains_expected(status: PublicStatus, reason: str | None, needle: str) -> None:
    """[S2-TPL] Each status/reason maps to a Russian template string."""
    msg = render_message(status, reason=reason, count=42, categories="cpu, gpu")
    assert isinstance(msg, str) and msg.strip()
    assert needle.lower() in msg.lower() or needle in msg
    if status == "category_unsupported":
        assert "cpu, gpu" in msg
    if status in {"clarify", "results"} and reason != "rephrase" and reason != "empty":
        assert "42" in msg


def test_clarify_without_known_reason_falls_back() -> None:
    """[S2-TPL] Unknown clarify reason still yields a non-empty message."""
    msg = render_message("clarify", reason=None, count=1)
    assert msg.strip()
