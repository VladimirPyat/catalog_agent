"""Сохранение снимка таблицы результатов после хода ``results`` и привязка токена к сообщению."""

from __future__ import annotations

import logging

from fastapi import Request

from api.chat_service import WEB_CHANNEL, ChatTurnResult
from api.chat_view import load_results_snapshot_rows
from api.http_common import (
    agent_config,
    chat_service,
    results_store,
    session_factory,
    web_config,
)

logger = logging.getLogger(__name__)


def _warrants_results_table(
    *,
    count: int | None,
    shown: int,
    min_count: int,
) -> bool:
    if count is None:
        return False
    return count > min_count or (shown > 0 and shown < count)


def maybe_store_results_table(
    request: Request,
    conversation_id: str,
    result: ChatTurnResult,
) -> None:
    """Сохранить снимок выборки (перезапрос БД), если ход ``results`` требует таблицы.

    Порог — ``results_table_min_count`` или «показано меньше, чем найдено».
    Если снимок не удался (``load_results_snapshot_rows`` вернул ``None``),
    в лог пишется предупреждение и ничего не сохраняется: нет токена и нет
    ссылки «Открыть все …»; сам ход чата не меняется.
    """
    reply = result.reply
    if reply.status != "results":
        return
    assistant = next(
        (m for m in reversed(result.messages) if m.role == "assistant"),
        None,
    )
    if assistant is None or assistant.status != "results":
        return
    shown = len(assistant.cards) if assistant.cards else len(assistant.products)
    config = web_config(request)
    if not _warrants_results_table(
        count=assistant.count,
        shown=shown,
        min_count=config.results_table_min_count,
    ):
        return
    assert assistant.count is not None

    state = reply.state if isinstance(reply.state, dict) else {}
    category = reply.category or state.get("category")
    category_str = str(category) if category else None
    applied = state.get("applied") if isinstance(state.get("applied"), dict) else {}
    if not applied and isinstance(reply.applied, dict):
        applied = reply.applied

    rows = load_results_snapshot_rows(
        session_factory(request),
        category=category_str,
        applied=applied,
        count=assistant.count,
        max_rows=config.results_snapshot_max_rows,
        availability_order=agent_config(request).availability_order,
    )
    if rows is None:
        logger.warning(
            "results table link omitted conv=%s trace_id=%s",
            conversation_id[:8],
            assistant.trace_id,
        )
        return

    token = results_store(request).put(
        conversation_id=conversation_id,
        rows=rows,
        count=assistant.count,
        category=category_str,
    )
    chat_service(request).set_results_token(
        WEB_CHANNEL,
        conversation_id,
        trace_id=assistant.trace_id,
        token=token,
    )
