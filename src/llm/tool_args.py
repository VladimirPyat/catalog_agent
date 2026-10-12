"""Детерминированная починка JSON-аргументов tool_call (только недостающие закрывающие скобки)."""

from __future__ import annotations

import json

_CLOSERS = {"{": "}", "[": "]"}


def repair_json_args(raw: str) -> tuple[str, bool]:
    """Дописывает недостающие `}` / `]` в конец аргументов; возвращает (строка, починено ли).

    Чинится только обрыв вне строкового литерала с незакрытыми скобками, и только если
    результат — JSON-объект. Во всех остальных случаях возвращается исходная строка.
    """
    try:
        json.loads(raw)
    except ValueError:
        pass
    else:
        return raw, False

    stack: list[str] = []
    in_string = False
    escaped = False
    for ch in raw:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in _CLOSERS:
            stack.append(_CLOSERS[ch])
        elif ch in "}]":
            if not stack or stack[-1] != ch:
                return raw, False
            stack.pop()
    if in_string or not stack:
        return raw, False

    body = raw.rstrip()
    if body.endswith(","):
        body = body[:-1].rstrip()
    candidate = body + "".join(reversed(stack))
    try:
        payload = json.loads(candidate)
    except ValueError:
        return raw, False
    if not isinstance(payload, dict):
        return raw, False
    return candidate, True
