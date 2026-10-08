"""Шаг `prep`: прайс-лист → общие колонки по категориям + отчёт о разделах.

Пишет `<base_dir>/<slug>.csv` (общий блок контракта `catalog_csv`) и
`<reports_dir>/prep_report.csv`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import PROJECT_ROOT, CatalogBuildError
from .schemas import PriceListProfile
from .text import collapse_ws, fix_leading_dots, split_last_bracket, write_csv
from .xlsx_reader import ItemRow, SectionRow, iter_rows, read_price_list_date

BASE_COLUMNS = [
    "source",
    "source_id",
    "price_list_date",
    "category",
    "section_path",
    "name_raw",
    "name",
    "model_code",
    "price",
    "availability",
]
REPORT_COLUMNS = ["status", "section_path", "category", "rows", "excluded", "source_id", "reason"]

_CENT = Decimal("0.01")


@dataclass
class _Section:
    path: str
    category: str | None
    rows: int = 0
    excluded: list[tuple[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class PrepStats:
    """Итог по категории: сколько строк записано и сколько исключено."""

    rows: int
    excluded: int


def clean_name(name_raw: str, product_prefix: re.Pattern[str]) -> tuple[str, str]:
    """(name, model_code): без `<id>` и последнего `[...]`, пробелы схлопнуты, точки-артефакты
    перед числами убраны."""
    text = product_prefix.sub("", collapse_ws(name_raw), count=1)
    text, model_code = split_last_bracket(text)
    return collapse_ws(fix_leading_dots(text)), model_code


def map_availability(raw: str, profile: PriceListProfile) -> str | None:
    """Код наличия `in_stock` / `out_of_stock` / `on_order`; None — значение неизвестно."""
    value = collapse_ws(raw)
    cfg = profile.availability
    if value in cfg.in_stock:
        return "in_stock"
    if value in cfg.out_of_stock:
        return "out_of_stock"
    if any(value.startswith(prefix) for prefix in cfg.on_order_prefixes):
        return "on_order"
    return None


def _price(value: object, row_no: int) -> str:
    if isinstance(value, bool):
        raise CatalogBuildError(f"row {row_no}: price is not a number: {value!r}")
    try:
        number = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation as exc:
        raise CatalogBuildError(f"row {row_no}: price is not a number: {value!r}") from exc
    return str(number.quantize(_CENT))


def run_prep(
    profile: PriceListProfile,
    base_dir: Path,
    reports_dir: Path,
    categories: list[str] | None = None,
) -> dict[str, PrepStats]:
    """Разбирает прайс и пишет базовые CSV выбранных категорий (по умолчанию — всех)."""
    selected = profile.categories if categories is None else categories
    unknown = sorted(set(selected) - set(profile.categories))
    if unknown:
        raise CatalogBuildError(f"categories not in profile {profile.profile!r}: {unknown}")

    path = PROJECT_ROOT / profile.file
    source = Path(profile.file).name
    list_date = read_price_list_date(path, profile).isoformat()
    product_re = re.compile(profile.product_pattern)
    excludes = [(re.compile(rule.pattern), rule.reason) for rule in profile.exclude]

    sections: dict[str, _Section] = {}
    stack: list[str] = []
    current: _Section | None = None
    by_category: dict[str, list[dict[str, str]]] = {slug: [] for slug in profile.categories}
    seen_ids: dict[str, int] = {}

    for row in iter_rows(path, profile):
        if isinstance(row, SectionRow):
            del stack[row.level :]
            stack.append(row.title)
            section_path = "/".join(stack)
            current = sections.setdefault(
                section_path, _Section(section_path, profile.sections.get(section_path))
            )
            continue

        assert isinstance(row, ItemRow)
        category = current.category if current is not None else None
        match = product_re.match(row.name_raw.strip())
        if category is None:
            if current is not None and match is not None:
                current.rows += 1
            continue
        assert current is not None
        if match is None:
            raise CatalogBuildError(f"row {row.row_no}: not a product row in {current.path!r}")

        source_id = match.group(1)
        if source_id in seen_ids:
            raise CatalogBuildError(
                f"row {row.row_no}: duplicate source_id {source_id} (row {seen_ids[source_id]})"
            )
        seen_ids[source_id] = row.row_no

        reason = next((r for rx, r in excludes if rx.search(row.name_raw)), None)
        if reason is not None:
            current.excluded.append((source_id, reason))
            continue

        availability = map_availability(row.availability_raw, profile)
        if availability is None:
            raise CatalogBuildError(
                f"row {row.row_no}: unknown availability {row.availability_raw!r}"
            )
        name, model_code = clean_name(row.name_raw, product_re)
        current.rows += 1
        by_category[category].append(
            {
                "source": source,
                "source_id": source_id,
                "price_list_date": list_date,
                "category": category,
                "section_path": current.path,
                "name_raw": row.name_raw.replace("\r\n", " ").replace("\n", " "),
                "name": name,
                "model_code": model_code,
                "price": _price(row.price, row.row_no),
                "availability": availability,
            }
        )

    missing = sorted(set(profile.sections) - set(sections))
    if missing:
        raise CatalogBuildError(f"mapped sections not found in the price list: {missing}")

    stats: dict[str, PrepStats] = {}
    for slug in selected:
        rows = sorted(by_category[slug], key=lambda r: r["source_id"])
        write_csv(base_dir / f"{slug}.csv", BASE_COLUMNS, rows)
        excluded = sum(len(s.excluded) for s in sections.values() if s.category == slug)
        stats[slug] = PrepStats(rows=len(rows), excluded=excluded)

    write_csv(reports_dir / "prep_report.csv", REPORT_COLUMNS, _report_rows(sections))
    return stats


def _report_rows(sections: dict[str, _Section]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for section in sections.values():
        out.append(
            {
                "status": "mapped" if section.category else "skipped",
                "section_path": section.path,
                "category": section.category or "",
                "rows": str(section.rows),
                "excluded": str(len(section.excluded)),
                "source_id": "",
                "reason": "",
            }
        )
        for source_id, reason in sorted(section.excluded):
            out.append(
                {
                    "status": "excluded",
                    "section_path": section.path,
                    "category": section.category or "",
                    "rows": "",
                    "excluded": "",
                    "source_id": source_id,
                    "reason": reason,
                }
            )
    return out
