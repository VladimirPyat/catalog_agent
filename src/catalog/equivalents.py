"""Равнозначные значения числовых фильтров: десятичный и двоичный объём накопителя.

Пользователь говорит «1 ТБ», а производитель пишет 1000 или 1024 ГБ. Для перечисленных
пар `$eq` / `$in` с одним значением ищут оба; `applied` остаётся таким, как прислал агент.
"""

from __future__ import annotations

CAPACITY_PAIRS: tuple[tuple[float, float], ...] = (
    (250, 256),
    (500, 512),
    (1000, 1024),
    (2000, 2048),
    (4000, 4096),
)

EQUIVALENT_PAIRS: dict[tuple[str, str], tuple[tuple[float, float], ...]] = {
    ("storage", "capacity"): CAPACITY_PAIRS,
}


def equivalent_numbers(category: str, key: str, value: float) -> list[float]:
    """Значение и равнозначные ему для атрибута `key` категории `category` (само значение — первым)."""
    out = [float(value)]
    for left, right in EQUIVALENT_PAIRS.get((category, key), ()):
        if float(value) == left:
            out.append(float(right))
        elif float(value) == right:
            out.append(float(left))
    return out
