"""OpenAI-совместимый транспорт: chat + tool calls, usage и latency."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    OpenAI,
    RateLimitError,
)

logger = logging.getLogger(__name__)

_TRANSIENT = (APIConnectionError, APITimeoutError, RateLimitError, APIStatusError)
_RETRY_STATUS = frozenset({408, 409, 429})


def _is_retryable(exc: BaseException) -> bool:
    """Повторять только сетевые сбои, таймауты, лимиты и 408/409/429/5xx; прочие 4xx — сразу наверх."""
    if isinstance(exc, APIConnectionError | APITimeoutError | RateLimitError):
        return True
    if isinstance(exc, APIStatusError):
        return exc.status_code in _RETRY_STATUS or exc.status_code >= 500
    return False


@dataclass(frozen=True)
class Usage:
    """Токены и задержка одного вызова."""

    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0


@dataclass(frozen=True)
class ToolCall:
    """Один вызов инструмента от модели."""

    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class AssistantTurn:
    """Ответ ассистента: текст и/или tool_calls + usage."""

    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    raw_id: str | None = None


@runtime_checkable
class LLMClient(Protocol):
    """Интерфейс транспорта для агента и offline-fake."""

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: Any = None,
        response_format: dict[str, Any] | None = None,
    ) -> AssistantTurn: ...


class OpenAICompatibleClient:
    """Клиент через `openai` SDK и произвольный OpenAI-compatible `base_url`."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        temperature: float = 0.0,
        retries: int = 3,
    ) -> None:
        if not api_key:
            raise ValueError("API key is empty for the selected provider")
        self._model = model
        self._temperature = temperature
        self._retries = max(0, retries)
        self._client = OpenAI(api_key=api_key, base_url=base_url)

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: Any = None,
        response_format: dict[str, Any] | None = None,
    ) -> AssistantTurn:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": self._temperature,
        }
        if tools is not None:
            kwargs["tools"] = tools
        if tool_choice is not None:
            kwargs["tool_choice"] = tool_choice
        if response_format is not None:
            kwargs["response_format"] = response_format

        attempts = self._retries + 1
        last_exc: BaseException | None = None
        for attempt in range(attempts):
            started = time.perf_counter()
            try:
                response = self._client.chat.completions.create(**kwargs)
            except _TRANSIENT as exc:
                if not _is_retryable(exc):
                    logger.warning(
                        "llm request rejected attempt=%s/%s type=%s status=%s",
                        attempt + 1,
                        attempts,
                        type(exc).__name__,
                        getattr(exc, "status_code", None),
                    )
                    raise
                last_exc = exc
                # Do not put response bodies that might echo secrets into logs.
                logger.warning(
                    "llm transport error attempt=%s/%s type=%s",
                    attempt + 1,
                    attempts,
                    type(exc).__name__,
                )
                if attempt + 1 >= attempts:
                    break
                time.sleep(min(2**attempt * 0.25, 2.0))
                continue
            latency_ms = int((time.perf_counter() - started) * 1000)
            choice = response.choices[0].message
            tool_calls: list[ToolCall] = []
            for tc in choice.tool_calls or []:
                tool_calls.append(
                    ToolCall(
                        id=tc.id,
                        name=tc.function.name,
                        arguments=tc.function.arguments or "{}",
                    )
                )
            usage_raw = response.usage
            usage = Usage(
                input_tokens=int(getattr(usage_raw, "prompt_tokens", 0) or 0),
                output_tokens=int(getattr(usage_raw, "completion_tokens", 0) or 0),
                latency_ms=latency_ms,
            )
            return AssistantTurn(
                content=choice.content,
                tool_calls=tool_calls,
                usage=usage,
                raw_id=response.id,
            )
        assert last_exc is not None
        raise last_exc
