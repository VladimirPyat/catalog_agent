"""Именованные преобразования значений, на которые ссылаются конфиги категорий.

Единственное место для логики, которую неудобно выразить регуляркой.
"""

from __future__ import annotations

import re
from collections.abc import Callable

_GPU_CHIP = re.compile(r"^(GTX|GT|RTX|RX|R\d)(\d+)(.*)$")


def gpu_chip(raw: str) -> str:
    """Каноническое имя видеочипа: `RTX5060Ti` → `RTX 5060 Ti`, `GF210` → `GT 210`,
    `R5230` → `R5 230`, `GTX1660Super` → `GTX 1660 Super`."""
    text = raw.replace(" ", "")
    if text.startswith("GF"):
        text = "GT" + text[2:]
    match = _GPU_CHIP.match(text)
    if match is None:
        return raw
    prefix, number, suffix = match.groups()
    return f"{prefix} {number} {suffix}".strip()


def nospace(raw: str) -> str:
    """Убирает пробелы: `LGA 1151` → `LGA1151`."""
    return raw.replace(" ", "")


TRANSFORMS: dict[str, Callable[[str], str]] = {
    "gpu_chip": gpu_chip,
    "nospace": nospace,
    "upper": str.upper,
}
