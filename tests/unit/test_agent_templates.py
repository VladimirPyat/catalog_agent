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


# --- fix_008: category label in clarify/results texts -------------------------

LABEL = "Процессоры"
TOO_MANY_LABEL = (
    "Найдено 283 позиций в категории «Процессоры» — слишком много для удобного выбора. "
    "Уточните фильтры или сузьте запрос."
)
RESULTS_LABEL = "Найдено 12 позиций в категории «Процессоры». Ниже подходящие товары из каталога."
EMPTY_LABEL = (
    "По выбранным фильтрам в категории «Процессоры» ничего не найдено. Измените условия поиска "
    "(категория и применённые фильтры сохранены в ответе)."
)
TOO_MANY_PLAIN = (
    "Найдено 283 позиций — слишком много для удобного выбора. "
    "Уточните фильтры или сузьте запрос."
)
RESULTS_PLAIN = "Найдено 12 позиций. Ниже подходящие товары из каталога."
EMPTY_PLAIN = (
    "По выбранным фильтрам ничего не найдено. Измените условия поиска "
    "(категория и применённые фильтры сохранены в ответе)."
)


def test_fix008_templates_with_label() -> None:
    """[FIX008-B-tpl] Exact texts from agent_reply.md § Message templates."""
    too_many = render_message("clarify", reason="too_many", count=283, category_label=LABEL)
    results = render_message("results", count=12, category_label=LABEL)
    empty = render_message("clarify", reason="empty", category_label=LABEL)
    assert too_many == TOO_MANY_LABEL
    assert results == RESULTS_LABEL
    assert empty == EMPTY_LABEL
    assert "в категории «Процессоры»" in empty and "ничего не найдено" in empty


@pytest.mark.parametrize("label", [None, "", "   "])
def test_fix008_templates_fallback(label: str | None) -> None:
    """[FIX008-B-fallback] No label → exactly the pre-fix_008 texts."""
    too_many = render_message("clarify", reason="too_many", count=283, category_label=label)
    results = render_message("results", count=12, category_label=label)
    empty = render_message("clarify", reason="empty", category_label=label)
    assert too_many == TOO_MANY_PLAIN
    assert results == RESULTS_PLAIN
    assert empty == EMPTY_PLAIN
    for msg in (too_many, results, empty):
        assert "в категории" not in msg
        assert "«—»" not in msg


def test_fix008_templates_default_arg_is_fallback() -> None:
    """[FIX008-B-fallback] Callers that do not pass category_label keep old texts."""
    assert render_message("results", count=12) == RESULTS_PLAIN
    assert render_message("clarify", reason="too_many", count=283) == TOO_MANY_PLAIN


@pytest.mark.parametrize("status", ["category_unsupported", "out_of_scope"])
def test_fix008_templates_other_statuses_ignore_label(status: PublicStatus) -> None:
    """[FIX008-B-other] Label ignored for non clarify/results templates."""
    plain = render_message(status, categories="cpu, gpu")
    labelled = render_message(status, categories="cpu, gpu", category_label=LABEL)
    assert labelled == plain
    assert "в категории" not in labelled
