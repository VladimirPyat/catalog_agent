"""Контекст HTML-страницы чата: лента, трассы, фасеты, строка статуса и чипы фильтров."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Request

from api.chat_service import WEB_CHANNEL, ChatMessage
from api.chat_view import (
    build_applied_filters,
    build_clarify_facets,
    build_selection_status,
    category_label,
    db_price_range,
    format_price_rub,
)
from api.http_common import (
    chat_service,
    client_ip,
    session_factory,
    taxonomy,
    traces_dir,
    web_config,
)
from api.traces import read_trace_summary


def _display_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy cards with ``price_display`` for HTML (do not mutate session)."""
    out: list[dict[str, Any]] = []
    for card in cards:
        row = dict(card)
        row["price_display"] = format_price_rub(card.get("price"))
        out.append(row)
    return out


def _message_for_html(msg: ChatMessage) -> dict[str, Any]:
    data = msg.model_dump()
    data["cards"] = _display_cards(msg.cards)
    return data


def _build_traces_by_id(
    messages: list[ChatMessage],
    traces_dir: Path,
    *,
    enabled: bool,
) -> dict[str, dict[str, Any]]:
    if not enabled:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for msg in messages:
        if msg.role != "assistant" or not msg.trace_id:
            continue
        if msg.trace_id in out:
            continue
        summary = read_trace_summary(msg.trace_id, traces_dir)
        if summary is not None:
            out[msg.trace_id] = summary
    return out


def chat_page_context(
    request: Request,
    *,
    conversation_id: str,
    banner: str | None = None,
) -> dict[str, Any]:
    """Собрать контекст шаблона ``pages/chat.html`` для диалога.

    Лента — newest-first, карточки с ``price_display``; трассы по ``trace_id``
    (если включена панель); фасеты ``clarify``; строка статуса выборки с
    диапазоном цен из БД; чипы «Уже учтено». ``banner`` — текст баннера ошибки.
    ``quota_status`` — счётчик лимита для шапки (или ``None``),
    ``max_message_chars`` — ``maxlength`` поля ввода.
    """
    service = chat_service(request)
    config = web_config(request)
    messages, hints, state = service.get_session_snapshot(WEB_CHANNEL, conversation_id)

    # HTML newest-first; JSON /v1/chat history stays chronological in the store.
    display_messages = [_message_for_html(m) for m in reversed(messages)]

    traces_by_id = _build_traces_by_id(
        messages,
        traces_dir(request),
        enabled=config.show_trace_panel,
    )
    clarify_facets = build_clarify_facets(messages)

    tax = taxonomy(request)
    label = category_label(tax, state.category)
    price_bounds = None
    if state.category:
        price_bounds = db_price_range(
            session_factory(request),
            state.category,
            state.applied,
        )
    selection_status = build_selection_status(
        state=state,
        messages=messages,
        label=label,
        price_bounds=price_bounds,
    )
    applied_filters = build_applied_filters(tax, state)

    return {
        "request": request,
        "messages": display_messages,
        "hints": hints,
        "banner": banner,
        "show_trace_panel": config.show_trace_panel,
        "traces_by_id": traces_by_id,
        "clarify_facets": clarify_facets,
        "selection_status": selection_status,
        "applied_filters": applied_filters,
        "conversation_id": conversation_id,
        "quota_status": service.quota_status(client_ip(request)),
        "max_message_chars": config.max_message_chars,
    }
