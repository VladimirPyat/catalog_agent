"""Публичный ответ агента, состояние сессии и структурированные выходы LLM."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PublicStatus = Literal[
    "bad_input",
    "abuse_suspect",
    "out_of_scope",
    "category_unsupported",
    "multiclass_unsupported",
    "clarify",
    "results",
    "error",
]

ClarifyReason = Literal["too_many", "empty", "rephrase"]
ClassifierDisposition = Literal[
    "ok",
    "out_of_scope",
    "category_unsupported",
    "multiclass_unsupported",
    "abuse_suspect",
]
Phase = Literal["classify", "search"]
FinishReason = Literal["goal_reached", "max_attempts"]
FinishOutcome = Literal["results", "clarify"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ClassifierResult(_Model):
    """Структурированный выход классификатора (не публичный ответ)."""

    disposition: ClassifierDisposition
    category: str | None = None


class FinishPayload(_Model):
    """Терминальный маркер поиска (agent-level, не executor)."""

    reason: FinishReason
    outcome: FinishOutcome
    clarify_reason: ClarifyReason | None = None


class OptionItem(_Model):
    """Вариант уточнения для UI."""

    label: str = ""
    value: str = ""
    count: int = 0


class ProductRef(_Model):
    """Ссылка на товар только по id из executor."""

    id: int


class AgentReply(_Model):
    """Публичный ответ агента (`agent_reply`)."""

    status: PublicStatus
    reason: str | None = None
    message: str
    category: str | None = None
    applied: dict[str, Any] = Field(default_factory=dict)
    count: int | None = None
    options: list[dict[str, Any]] = Field(default_factory=list)
    products: list[dict[str, int]] = Field(default_factory=list)
    state: dict[str, Any] = Field(default_factory=dict)
    trace_id: str


class SessionState(_Model):
    """Код владеет памятью диалога (D-009)."""

    model_config = ConfigDict(extra="forbid")

    phase: Phase = "classify"
    category: str | None = None
    applied: dict[str, Any] = Field(default_factory=dict)
    count: int | None = None
    ids: list[int] = Field(default_factory=list)
    options: list[dict[str, Any]] = Field(default_factory=list)
    clarify_used: bool = False
    mode: Literal["dual", "single"] = "dual"
    history: list[dict[str, Any]] = Field(default_factory=list)

    def snapshot(self) -> dict[str, Any]:
        """Снимок для ответа и трассировки."""
        return self.model_dump()
