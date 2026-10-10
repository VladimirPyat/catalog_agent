"""Русские шаблоны сообщений по статусу (модель текст не сочиняет)."""

from __future__ import annotations

from typing import Any

from agent.models import PublicStatus

_TEMPLATES: dict[tuple[PublicStatus, str | None], str] = {
    ("bad_input", None): (
        "Похоже, запрос пустой или нечитаемый. Опишите нужные комплектующие обычным текстом."
    ),
    ("abuse_suspect", None): (
        "Подозрительный ввод. При повторе доступ может быть ограничен. "
        "Задайте вопрос о комплектующих обычным текстом."
    ),
    ("out_of_scope", None): (
        "Извините, я помогаю только с подбором комплектующих из каталога."
    ),
    ("category_unsupported", None): (
        "Такой категории нет в нашем каталоге. Доступны: {categories}."
    ),
    ("multiclass_unsupported", None): (
        "В этой версии можно подобрать одну категорию за раз. Уточните, что именно нужно."
    ),
    ("clarify", "too_many"): (
        "Найдено {count} позиций — слишком много для удобного выбора. "
        "Уточните фильтры или сузьте запрос."
    ),
    ("clarify", "empty"): (
        "По выбранным фильтрам ничего не найдено. Измените условия поиска "
        "(категория и применённые фильтры сохранены в ответе)."
    ),
    ("clarify", "rephrase"): (
        "Не удалось однозначно понять запрос. Переформулируйте, пожалуйста."
    ),
    ("results", None): "Найдено {count} позиций. Ниже подходящие товары из каталога.",
    ("error", None): "Сервис временно недоступен. Попробуйте позже.",
}


def render_message(
    status: PublicStatus,
    *,
    reason: str | None = None,
    count: int | None = None,
    categories: str | None = None,
) -> str:
    """Текст шаблона для статуса (+ reason)."""
    key: tuple[PublicStatus, str | None]
    if status == "clarify":
        key = (status, reason)
    else:
        key = (status, None)
    template = _TEMPLATES.get(key) or _TEMPLATES.get((status, None))
    if template is None:
        template = _TEMPLATES[("error", None)]
    values: dict[str, Any] = {
        "count": count if count is not None else "?",
        "categories": categories or "—",
    }
    try:
        return template.format(**values)
    except (KeyError, ValueError):
        return template
