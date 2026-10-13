"""Обогащение id товаров карточками UI поверх `catalog.cards.cards_by_ids`.

На каждый id — ровно одна запись в исходном порядке: настоящая карточка или
заглушка ``{"id": <int>, "placeholder": "not_found" | "unavailable"}``.
У настоящих карточек ключа ``placeholder`` нет.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from catalog.cards import cards_by_ids

logger = logging.getLogger(__name__)

PLACEHOLDER_NOT_FOUND = "not_found"
PLACEHOLDER_UNAVAILABLE = "unavailable"


def load_cards(
    session_factory: Callable[[], Session],
    ids: Sequence[int],
) -> list[dict[str, Any]]:
    """Загрузить карточки по id: одна запись на id, порядок как у ``ids``.

    Пустой ``ids`` → ``[]``. Сначала один пакетный ``cards_by_ids``; при
    ``LookupError`` — предупреждение в лог и разбор по одному id, отсутствующий
    (неизвестный или мягко удалённый) id → заглушка ``not_found``.
    ``SQLAlchemyError`` и прочие исключения (например, ``ValueError`` из
    сломанного ``config/cards.yaml``) не перехватываются — решает вызывающий.
    """
    if not ids:
        return []
    id_list = list(ids)
    with session_factory() as session:
        try:
            return list(cards_by_ids(session, id_list))
        except LookupError as exc:
            logger.warning("cards: missing product ids, resolving per id: %s", exc)
        out: list[dict[str, Any]] = []
        for product_id in id_list:
            try:
                out.extend(cards_by_ids(session, [product_id]))
            except LookupError:
                out.append({"id": product_id, "placeholder": PLACEHOLDER_NOT_FOUND})
        return out


def enrich_cards(
    session_factory: Callable[[], Session],
    ids: Sequence[int],
) -> list[dict[str, Any]]:
    """Карточки для чата: ``load_cards`` с обработкой ошибки БД.

    ``SQLAlchemyError`` → ``logger.exception`` с id и заглушка ``unavailable``
    на каждый id (HTTP-ответ остаётся 200). Остальные исключения пробрасываются.
    """
    try:
        return load_cards(session_factory, ids)
    except SQLAlchemyError:
        logger.exception("cards: DB error while loading ids=%s", list(ids))
        return [{"id": i, "placeholder": PLACEHOLDER_UNAVAILABLE} for i in ids]
