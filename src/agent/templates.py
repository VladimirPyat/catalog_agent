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
        "Найдено {count} позиций{in_category} — слишком много для удобного выбора. "
        "Уточните фильтры или сузьте запрос."
    ),
    ("clarify", "empty"): (
        "По выбранным фильтрам{in_category} ничего не найдено. Измените условия поиска "
        "(категория и применённые фильтры сохранены в ответе)."
    ),
    ("clarify", "rephrase"): (
        "Не удалось однозначно понять запрос. Переформулируйте, пожалуйста."
    ),
    ("results", None): (
        "Найдено {count} позиций{in_category}. Ниже подходящие товары из каталога."
    ),
    ("error", None): "Сервис временно недоступен. Попробуйте позже.",
}


def render_message(
    status: PublicStatus,
    *,
    reason: str | None = None,
    count: int | None = None,
    categories: str | None = None,
    category_label: str | None = None,
) -> str:
    """Текст шаблона для статуса (+ reason).

    ``category_label`` — подпись категории из таксономии (не slug); при непустом
    значении в шаблоны ``clarify``/``results`` вставляется «в категории «…»».
    """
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
    label = (category_label or "").strip()
    values["in_category"] = f" в категории «{label}»" if label else ""
    try:
        return template.format(**values)
    except (KeyError, ValueError):
        return template
