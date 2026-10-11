"""Предохранитель входа без LLM."""

from __future__ import annotations

import base64
import binascii
import json
import re
from typing import Literal

GateVerdict = Literal["ok", "bad_input", "abuse_suspect"]


def pre_agent_gate(text: str) -> GateVerdict:
    """Пустой ввод → bad_input; JSON-объект или base64-подобный payload → abuse_suspect.

    Смысловые prompt-injection / jailbreak **не** ловятся здесь (только структура).
    Их классифицирует LLM (`disposition=abuse_suspect` в classify / single).
    """
    if text is None or not str(text).strip():
        return "bad_input"
    stripped = str(text).strip()

    try:
        parsed = json.loads(stripped)
    except (json.JSONDecodeError, ValueError):
        parsed = None
    if isinstance(parsed, dict):
        return "abuse_suspect"

    if _looks_like_base64(stripped):
        return "abuse_suspect"
    return "ok"


def _looks_like_base64(text: str) -> bool:
    """Грубый эвристический детект base64-payload (не обычный текст запроса)."""
    compact = "".join(text.split())
    if len(compact) < 8 or len(compact) % 4 != 0:
        return False
    if not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", compact):
        return False
    # Catalog queries are short token phrases with spaces — ignore those.
    tokens = text.split()
    if len(tokens) >= 2 and any(len(t) < 12 for t in tokens):
        return False
    if re.search(r"[а-яА-ЯёЁ]", text):
        return False
    # Padding is a strong signal: allow short tokens (e.g. Q15c Hello World).
    # Unpadded blobs still need a longer footprint to avoid false positives.
    padded = compact.endswith("=")
    if not padded and len(compact) < 48:
        return False
    try:
        raw = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError):
        return False
    return len(raw) >= (4 if padded else 24)
