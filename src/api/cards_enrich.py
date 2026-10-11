"""Обогащение id товаров карточками UI; soft-fail без ticket `catalog.cards`."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import Any

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def enrich_cards(
    session_factory: Callable[[], Session],
    ids: Sequence[int],
) -> list[dict[str, Any]]:
    """Вернуть карточки по id или `[]`, если модуль/lookup недоступен.

    Не пробрасывает исключения в маршрут при отсутствии ticket или LookupError.
    """
    if not ids:
        return []
    try:
        from catalog.cards import cards_by_ids
    except ImportError:
        logger.info("catalog.cards unavailable; skipping card enrichment")
        return []
    try:
        with session_factory() as session:
            return list(cards_by_ids(session, list(ids)))
    except LookupError as exc:
        logger.info("card enrichment lookup miss for ids=%s: %s", list(ids), exc)
        return []
    except Exception:
        logger.exception("card enrichment failed for ids=%s", list(ids))
        return []
