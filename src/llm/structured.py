"""Разбор структурированного JSON-ответа с циклом починки (`json_retries`)."""

from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import BaseModel, ValidationError

from llm.client import AssistantTurn, LLMClient, Usage

logger = logging.getLogger(__name__)


class StructuredParseError(ValueError):
    """Не удалось разобрать ответ модели в целевую pydantic-модель."""


def _extract_json_object(text: str) -> Any:
    text = text.strip()
    if not text:
        raise json.JSONDecodeError("empty", text, 0)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise
        return json.loads(text[start : end + 1])


def complete_structured[T: BaseModel](
    client: LLMClient,
    messages: list[dict[str, Any]],
    model: type[T],
    *,
    json_retries: int = 2,
    response_format: dict[str, Any] | None = None,
) -> tuple[T, AssistantTurn]:
    """Вызывает LLM и валидирует JSON в `model`; при ошибке — до `json_retries` повторных запросов."""
    work = list(messages)
    fmt = response_format if response_format is not None else {"type": "json_object"}
    total_usage = Usage()
    last_error = "invalid structured output"
    last_turn: AssistantTurn | None = None

    attempts = max(0, json_retries) + 1
    for attempt in range(attempts):
        turn = client.complete(work, response_format=fmt)
        last_turn = turn
        total_usage = Usage(
            input_tokens=total_usage.input_tokens + turn.usage.input_tokens,
            output_tokens=total_usage.output_tokens + turn.usage.output_tokens,
            latency_ms=total_usage.latency_ms + turn.usage.latency_ms,
        )
        content = turn.content or ""
        try:
            payload = _extract_json_object(content)
            parsed = model.model_validate(payload)
            merged = AssistantTurn(
                content=turn.content,
                tool_calls=turn.tool_calls,
                usage=total_usage,
                raw_id=turn.raw_id,
            )
            return parsed, merged
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            logger.info("structured parse failed attempt=%s/%s", attempt + 1, attempts)
            if attempt + 1 >= attempts:
                break
            work = [
                *work,
                {"role": "assistant", "content": content},
                {
                    "role": "user",
                    "content": (
                        "Your previous reply was not valid JSON for the required schema. "
                        f"Error: {last_error}. Reply with a single JSON object only."
                    ),
                },
            ]

    assert last_turn is not None
    raise StructuredParseError(last_error)
