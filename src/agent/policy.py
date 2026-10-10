"""Сопоставление finish + памяти поиска с публичным статусом."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from agent.config import AgentConfig
from agent.models import ClarifyReason, FinishPayload, SessionState

DecisionStatus = Literal["results", "clarify", "error"]


@dataclass(frozen=True)
class DeliveryDecision:
    """Решение кода о выдаче или уточнении."""

    status: DecisionStatus
    reason: ClarifyReason | None
    fetch_products: bool


def decide_from_memory(
    session: SessionState,
    config: AgentConfig,
    finish: FinishPayload | None,
) -> DeliveryDecision:
    """Пороги max_results / clarify_used важнее подсказки модели."""
    count = session.count
    if count is None:
        reason: ClarifyReason = "rephrase"
        if finish and finish.clarify_reason:
            reason = finish.clarify_reason
        return DeliveryDecision("clarify", reason, fetch_products=False)

    if count == 0:
        return DeliveryDecision("clarify", "empty", fetch_products=False)

    if count > config.max_results:
        if not session.clarify_used:
            return DeliveryDecision("clarify", "too_many", fetch_products=False)
        return DeliveryDecision("results", None, fetch_products=True)

    return DeliveryDecision("results", None, fetch_products=True)


def mark_clarify_used(session: SessionState, decision: DeliveryDecision) -> None:
    """После первого too_many выставляем clarify_used."""
    if decision.status == "clarify" and decision.reason == "too_many":
        session.clarify_used = True


def options_for_reply(session: SessionState) -> list[dict[str, Any]]:
    """Опции для clarify из последнего get_options."""
    return list(session.options or [])


def products_payload(ids: list[int], max_ids: int) -> list[dict[str, int]]:
    """Id только из executor, обрезка по max_ids."""
    return [{"id": i} for i in ids[:max_ids]]
