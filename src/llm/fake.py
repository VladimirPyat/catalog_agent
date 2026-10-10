"""Скриптовый LLM-клиент для offline-проверок (без сети)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from llm.client import AssistantTurn, ToolCall, Usage


@dataclass
class ScriptedTurn:
    """Один заготовленный ответ: текст и/или tool_calls."""

    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=lambda: Usage(input_tokens=1, output_tokens=1, latency_ms=1))
    raw_id: str | None = "fake"


Responder = Callable[[list[dict[str, Any]], list[dict[str, Any]] | None], ScriptedTurn]


class FakeLLMClient:
    """Клиент по очереди `ScriptedTurn` или по `responder`."""

    def __init__(
        self,
        turns: Sequence[ScriptedTurn] | None = None,
        *,
        responder: Responder | None = None,
    ) -> None:
        self._turns = list(turns or [])
        self._responder = responder
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: Any = None,
        response_format: dict[str, Any] | None = None,
    ) -> AssistantTurn:
        self.calls.append(
            {
                "messages": messages,
                "tools": tools,
                "tool_choice": tool_choice,
                "response_format": response_format,
            }
        )
        if self._responder is not None:
            scripted = self._responder(messages, tools)
        elif self._turns:
            scripted = self._turns.pop(0)
        else:
            raise RuntimeError("FakeLLMClient: no scripted turns left")
        return AssistantTurn(
            content=scripted.content,
            tool_calls=list(scripted.tool_calls),
            usage=scripted.usage,
            raw_id=scripted.raw_id,
        )
