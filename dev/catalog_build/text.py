"""Текстовые помощники: очистка наименований, числа, запись CSV."""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path

_WS = re.compile(r"\s+")
# ".8Gb", ". 500Gb" after a space or at the start: the dot is a price-list artefact.
_LEADING_DOT = re.compile(r"(?<!\S)\.\s?(?=\d)")
_LAST_BRACKET = re.compile(r"\s*\[([^\[\]]*)\]\s*$")


def collapse_ws(text: str) -> str:
    """Схлопывает пробельные символы (включая переводы строк) в один пробел."""
    return _WS.sub(" ", text).strip()


def fix_leading_dots(text: str) -> str:
    """Убирает точку-артефакт перед числом: `.8Gb` → `8Gb`, `. 500Gb` → `500Gb`."""
    return _LEADING_DOT.sub("", text)


def split_last_bracket(text: str) -> tuple[str, str]:
    """Отделяет последний `[...]` в конце строки: (текст без него, содержимое скобок)."""
    match = _LAST_BRACKET.search(text)
    if match is None:
        return text, ""
    return text[: match.start()], collapse_ws(match.group(1))


def parse_number(raw: str) -> Decimal:
    """Число из текста; запятая допускается как десятичный разделитель."""
    try:
        return Decimal(raw.strip().replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError(f"not a number: {raw!r}") from exc


def format_number(value: Decimal) -> str:
    """Число для CSV: целые без `.0` (`7200`), дробные без хвостовых нулей (`3.3`)."""
    if value == value.to_integral_value():
        return str(int(value))
    return format(value.normalize(), "f")


def write_csv(path: Path, columns: Sequence[str], rows: Iterable[Mapping[str, str]]) -> None:
    """Пишет CSV в UTF-8 без BOM, разделитель `,`, переводы строк `\\n`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def read_csv(path: Path) -> list[dict[str, str]]:
    """Читает CSV, записанный `write_csv`."""
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))
