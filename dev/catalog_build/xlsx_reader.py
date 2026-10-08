"""Чтение прайс-листа xlsx: строки-заголовки разделов и товарные строки."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import column_index_from_string

from . import CatalogBuildError
from .schemas import PriceListProfile


@dataclass(frozen=True)
class SectionRow:
    """Заголовок раздела: наименование заполнено, цена пустая."""

    row_no: int
    level: int
    title: str


@dataclass(frozen=True)
class ItemRow:
    """Строка с ценой (обычно товар `<NNNNNN> …`)."""

    row_no: int
    name_raw: str
    price: Any
    availability_raw: str


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _open_sheet(path: Path, sheet: str) -> Any:
    if not path.is_file():
        raise CatalogBuildError(f"price list not found: {path}")
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if sheet not in workbook.sheetnames:
        workbook.close()
        raise CatalogBuildError(f"{path}: no sheet {sheet!r}")
    return workbook


def read_price_list_date(path: Path, profile: PriceListProfile) -> date:
    """Дата прайса из строки `date_row` по `date_pattern` (формат дд.мм.гггг)."""
    workbook = _open_sheet(path, profile.sheet)
    try:
        sheet = workbook[profile.sheet]
        col = column_index_from_string(profile.columns.name)
        rows = sheet.iter_rows(
            min_row=profile.date_row, max_row=profile.date_row, values_only=True
        )
        cell = next(iter(rows), (None,) * col)[col - 1]
    finally:
        workbook.close()
    match = re.search(profile.date_pattern, str(cell or ""))
    if match is None:
        raise CatalogBuildError(f"row {profile.date_row}: no date in {cell!r}")
    return datetime.strptime(match.group(1), "%d.%m.%Y").date()


def iter_rows(path: Path, profile: PriceListProfile) -> Iterator[SectionRow | ItemRow]:
    """Строки данных начиная с `data_start_row`; пустые строки пропускаются."""
    idx_name = column_index_from_string(profile.columns.name) - 1
    idx_price = column_index_from_string(profile.columns.price) - 1
    idx_avail = column_index_from_string(profile.columns.availability) - 1
    indent = profile.section.indent_per_level

    workbook = _open_sheet(path, profile.sheet)
    try:
        sheet = workbook[profile.sheet]
        for row_no, row in enumerate(
            sheet.iter_rows(min_row=profile.data_start_row, values_only=True),
            start=profile.data_start_row,
        ):
            cells = list(row) + [None] * (max(idx_name, idx_price, idx_avail) + 1 - len(row))
            name = cells[idx_name]
            if _blank(name):
                continue
            name = str(name)
            price = cells[idx_price]
            if _blank(price):
                spaces = len(name) - len(name.lstrip(" "))
                yield SectionRow(row_no=row_no, level=spaces // indent, title=name.strip())
            else:
                avail = cells[idx_avail]
                yield ItemRow(
                    row_no=row_no,
                    name_raw=name,
                    price=price,
                    availability_raw="" if avail is None else str(avail),
                )
    finally:
        workbook.close()
