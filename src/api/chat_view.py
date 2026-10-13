"""Помощники представления чата: строка статуса, чипы фильтров, фасеты уточнения, строки снимка результатов."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from agent.models import SessionState
from api.cards_enrich import PLACEHOLDER_NOT_FOUND, load_cards
from api.chat_service import ChatMessage
from catalog.query import PRICE_KEY, Filters, find_product_ids, price_range
from catalog.taxonomy import Taxonomy

logger = logging.getLogger(__name__)


def format_price_rub(raw: Any) -> str | None:
    """Цена каталога (строка/число) в вид ``45 999 ₽``; ``None``, если цены нет."""
    if raw is None or raw == "":
        return None
    try:
        amount = Decimal(str(raw)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        text = str(raw).strip()
        return f"{text} ₽" if text else None
    as_int = int(amount)
    grouped = f"{as_int:,}".replace(",", " ")
    return f"{grouped} ₽"


def format_int_grouped(value: Any) -> str:
    """Целое число с пробелами между разрядами; нечисловое значение — как строка."""
    try:
        as_int = int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, TypeError):
        return str(value)
    return f"{as_int:,}".replace(",", " ")


def clarify_append_text(label: str, value: Any) -> str:
    """Фраза ``«{label}: {value}»``, дописываемая в поле ввода по значению фасета."""
    return f"{label}: {value}"


def _as_filters(applied: Mapping[str, Any]) -> Filters:
    return {k: v for k, v in applied.items() if isinstance(v, Mapping)}


def category_label(taxonomy: Taxonomy, slug: str | None) -> str | None:
    """Подпись категории из таксономии; неизвестный slug — сам slug, пустой — ``None``."""
    if not slug:
        return None
    cat = taxonomy.category(slug)
    return cat.label if cat is not None else slug


def latest_assistant_count(messages: list[ChatMessage], state: SessionState) -> int | None:
    """Число найденных товаров: ``state.count`` или ``count`` последнего ответа ассистента."""
    if state.count is not None:
        return state.count
    for msg in reversed(messages):
        if msg.role == "assistant" and msg.count is not None:
            return msg.count
    return None


def db_price_range(
    session_factory: Callable[[], Session],
    category: str,
    applied: Mapping[str, Any],
) -> tuple[int | float, int | float] | None:
    """Мин/макс цена для категории и применённых фильтров; ``None`` — без цены.

    Две попытки: с фильтрами, затем по всей категории (``{}``), если фильтры
    непустые. ``ValueError`` (фильтры не прошли проверку ``catalog.query``,
    например заглушечные ключи) → info-лог и переход к следующей попытке.
    ``SQLAlchemyError`` → ``logger.exception`` и сразу ``None`` (строка статуса
    без «по цене»). Прочие исключения пробрасываются.
    """
    filters = _as_filters(applied)
    attempts: list[Filters] = [filters]
    if filters:
        attempts.append({})
    for attempt in attempts:
        try:
            with session_factory() as session:
                bounds = price_range(session, category, attempt)
        except ValueError as exc:
            logger.info(
                "price_range: filters rejected, fallback to category range "
                "category=%s keys=%s err=%s",
                category,
                sorted(attempt),
                exc,
            )
            continue
        except SQLAlchemyError:
            logger.exception("price_range: DB error category=%s", category)
            return None
        if bounds is not None:
            return bounds
    return None


def build_selection_status(
    *,
    state: SessionState,
    messages: list[ChatMessage],
    label: str | None,
    price_bounds: tuple[int | float, int | float] | None,
) -> str | None:
    """``Найдено N товаров в категории … [по цене от … до … ₽]``.

    Показывается только пока диалог ждёт уточнения после ``clarify``
    (``state.phase == "search"``); после ``results`` и отказов — ``None``.
    """
    if state.phase != "search" or not state.category:
        return None
    count = latest_assistant_count(messages, state)
    if count is None:
        return None
    cat = label or state.category
    line = f"Найдено {format_int_grouped(count)} товаров в категории {cat}"
    if price_bounds is not None:
        lo, hi = price_bounds
        line += (
            f" по цене от {format_int_grouped(lo)} до {format_int_grouped(hi)} ₽"
        )
    return line


def _format_ops_value(ops: Mapping[str, Any]) -> str:
    if "$eq" in ops:
        return str(ops["$eq"])
    if "$in" in ops:
        raw = ops["$in"]
        if isinstance(raw, (list, tuple)):
            return ", ".join(str(v) for v in raw)
        return str(raw)
    parts: list[str] = []
    if "$gte" in ops:
        parts.append(f"от {format_int_grouped(ops['$gte'])}")
    if "$lte" in ops:
        parts.append(f"до {format_int_grouped(ops['$lte'])}")
    if parts:
        return " ".join(parts)
    try:
        return json.dumps(dict(ops), ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(dict(ops))


def build_applied_filters(
    taxonomy: Taxonomy,
    state: SessionState,
) -> list[dict[str, str]]:
    """Чипы «Уже учтено» из ``SessionState.applied``: ``{key, label, value}``.

    ``key`` уходит в чекбокс ``remove_filter`` основной формы чата: отмеченные
    фильтры убираются при отправке сообщения. Показываются только пока диалог
    ждёт уточнения после ``clarify`` (``state.phase == "search"``); после
    ``results`` следующий запрос — новый поиск, поэтому чипов нет.
    """
    if state.phase != "search" or not state.category or not state.applied:
        return []
    cat = taxonomy.category(state.category)
    out: list[dict[str, str]] = []
    for key, ops in state.applied.items():
        if key == PRICE_KEY:
            label = "Цена"
        elif cat is not None:
            attr = cat.attribute(key)
            label = attr.label if attr is not None else key
        else:
            label = key
        if isinstance(ops, Mapping):
            value = _format_ops_value(ops)
        else:
            value = str(ops)
        out.append(
            {
                "key": str(key),
                "label": str(label),
                "value": value,
            }
        )
    return out


def build_clarify_facets(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    """Фасеты-кнопки уточнения; только если последний ответ ассистента — ``clarify``.

    Фасет цены пропускается; каждое значение — ``{label, text}`` для поля ввода.
    """
    latest = next((m for m in reversed(messages) if m.role == "assistant"), None)
    if latest is None or latest.status != "clarify" or not latest.options:
        return []
    facets: list[dict[str, Any]] = []
    for facet in latest.options:
        if not isinstance(facet, dict):
            continue
        key = facet.get("key")
        if key == PRICE_KEY:
            continue
        label = str(facet.get("label") or key or "")
        choices: list[dict[str, str]] = []
        for item in facet.get("values") or []:
            if not isinstance(item, dict) or "value" not in item:
                continue
            value = item["value"]
            choices.append(
                {
                    "label": str(value),
                    "text": clarify_append_text(label, value),
                }
            )
        if choices:
            facets.append({"label": label, "choices": choices})
    return facets


def rows_from_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Строки таблицы результатов из карточек.

    Заглушка ``placeholder`` → строка «Товар #id — карточка не найдена» /
    «… — карточка недоступна» без цены, наличия и кода модели.
    """
    rows: list[dict[str, Any]] = []
    for card in cards:
        placeholder = card.get("placeholder")
        if placeholder:
            note = (
                "карточка не найдена"
                if placeholder == PLACEHOLDER_NOT_FOUND
                else "карточка недоступна"
            )
            rows.append(
                {
                    "id": card.get("id"),
                    "name": f"Товар #{card.get('id')} — {note}",
                    "price_display": None,
                    "availability": "",
                    "model_code": "",
                }
            )
            continue
        rows.append(
            {
                "id": card.get("id"),
                "name": card.get("name") or f"Товар #{card.get('id')}",
                "price_display": format_price_rub(card.get("price")),
                "availability": card.get("availability") or "",
                "model_code": card.get("model_code") or "",
            }
        )
    return rows


def rows_from_products(products: list[dict[str, int]]) -> list[dict[str, Any]]:
    """Строки таблицы только по id товаров (``Товар #id``, без цены и наличия)."""
    return [
        {
            "id": p.get("id"),
            "name": f"Товар #{p.get('id')}",
            "price_display": None,
            "availability": "",
            "model_code": "",
        }
        for p in products
    ]


def load_results_snapshot_rows(
    session_factory: Callable[[], Session],
    *,
    category: str | None,
    applied: Mapping[str, Any],
    count: int,
    max_rows: int,
    availability_order: Sequence[str],
) -> list[dict[str, Any]] | None:
    """Перезапросить id (не больше ``min(count, max_rows)``) и собрать строки таблицы.

    Порядок — ``availability_order`` из конфига агента (``config/agent.yaml``).
    ``None`` = снимок не удался (нет категории, ``count <= 0``, ошибка БД или
    ``ValueError`` при перезапросе/загрузке карточек, ноль id) — ошибка или
    предупреждение в логе, вызывающий ничего не сохраняет. Прочие исключения
    пробрасываются. Отсутствующие карточки — строки-заглушки.
    """
    if not category or count <= 0:
        logger.warning(
            "results snapshot skipped: category=%s count=%s", category, count
        )
        return None

    filters = _as_filters(applied)
    try:
        with session_factory() as session:
            _total, ids = find_product_ids(
                session,
                category,
                filters,
                availability_order=list(availability_order),
                limit=min(count, max_rows),
            )
        cards = load_cards(session_factory, ids)
    except (SQLAlchemyError, ValueError):
        logger.exception(
            "results snapshot failed category=%s keys=%s",
            category,
            sorted(filters),
        )
        return None

    if not ids:
        logger.warning(
            "results snapshot: no ids category=%s count=%s", category, count
        )
        return None
    return rows_from_cards(cards)
