"""Шаг `extract`: базовые CSV + правила категории + дозаполнение → итоговые CSV и отчёты.

Порядок для каждой строки: правила (первое совпадение) → `default` → `derive` →
`applies_when` (неприменимые атрибуты пустые) → `allowed` → записи `<slug>.fill.yaml`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from . import CATEGORIES_DIR, CatalogBuildError
from .prep import BASE_COLUMNS
from .schemas import AttributeCfg, CategoryConfig, FillEntry, Scalar, load_category, load_fill
from .text import format_number, parse_number, read_csv, write_csv
from .transforms import TRANSFORMS

Value = Decimal | bool | str
REPORT_COLUMNS = ["source_id", "key", "status", "detail"]
COVERAGE_COLUMNS = ["category", "key", "agent_filterable", "filled", "total", "share"]


@dataclass(frozen=True)
class Coverage:
    filled: int
    total: int

    @property
    def share(self) -> float:
        return 1.0 if self.total == 0 else self.filled / self.total


@dataclass(frozen=True)
class ExtractStats:
    """Итог по категории: число строк и покрытие каждого атрибута."""

    rows: int
    coverage: dict[str, Coverage]
    filled_llm: int
    conflicts: int


class _Attr:
    """Атрибут конфига с заранее скомпилированными правилами и таблицей нормализации."""

    def __init__(self, cfg: AttributeCfg) -> None:
        self.cfg = cfg
        self.rules = [(rule, rule.compiled()) for rule in cfg.rules]
        self.lookup: dict[str, str] = {}
        for canonical, aliases in cfg.normalize.items():
            for alias in [canonical, *aliases]:
                self.lookup[alias.casefold()] = canonical
        self.derive = (
            [(canonical, re.compile(rx)) for canonical, rx in cfg.derive.map.items()]
            if cfg.derive
            else []
        )

    def coerce(self, value: Scalar) -> Value:
        """Значение из конфига/fill-файла → тип атрибута."""
        kind = self.cfg.type
        if kind == "bool":
            if not isinstance(value, bool):
                raise CatalogBuildError(f"{self.cfg.key}: expected bool, got {value!r}")
            return value
        if kind == "num":
            if isinstance(value, bool):
                raise CatalogBuildError(f"{self.cfg.key}: expected number, got {value!r}")
            return parse_number(str(value))
        return self.normalize(str(value))

    def normalize(self, text: str) -> str:
        text = " ".join(text.split())
        return self.lookup.get(text.casefold(), text)

    def from_text(self, text: str, scale: float | None) -> Value:
        if self.cfg.type == "num":
            number = parse_number(text)
            return number * Decimal(str(scale)) if scale is not None else number
        if self.cfg.type == "bool":
            raise CatalogBuildError(f"{self.cfg.key}: bool needs a rule `value`")
        return self.normalize(text)

    def match(self, name: str, section: str) -> Value | None:
        for rule, rx in self.rules:
            m = rx.search(section if rule.source == "section" else name)
            if m is None:
                continue
            if rule.value is not None:
                return self.coerce(rule.value)
            text = m.expand(rule.template) if rule.template is not None else m.group(rule.group)
            if rule.transform is not None:
                text = TRANSFORMS[rule.transform](text)
            return self.from_text(text, rule.scale)
        return None


def to_cell(value: Value | None) -> str:
    """Значение атрибута → ячейка CSV."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return format_number(value)
    return value


def _applies(attr: AttributeCfg, values: dict[str, Value | None]) -> bool:
    if not attr.applies_when:
        return True
    return all(to_cell(values.get(k)) in allowed for k, allowed in attr.applies_when.items())


def extract_category(
    cfg: CategoryConfig, rows: Sequence[dict[str, str]], fill: Sequence[FillEntry]
) -> tuple[list[dict[str, str]], list[dict[str, str]], ExtractStats]:
    """Извлекает атрибуты для строк категории; возвращает (строки CSV, отчёт, статистику)."""
    attrs = [_Attr(a) for a in cfg.attributes]
    by_key = {a.cfg.key: a for a in attrs}
    ids = {r["source_id"] for r in rows}
    fill_by_id: dict[str, list[FillEntry]] = {}
    for entry in fill:
        if entry.source_id not in ids:
            raise CatalogBuildError(f"{cfg.slug}.fill: no row {entry.source_id}")
        if entry.key not in by_key:
            raise CatalogBuildError(f"{cfg.slug}.fill: unknown key {entry.key!r}")
        fill_by_id.setdefault(entry.source_id, []).append(entry)

    out_rows: list[dict[str, str]] = []
    report: list[dict[str, str]] = []
    filled = {a.cfg.key: 0 for a in attrs}
    total = {a.cfg.key: 0 for a in attrs}
    filled_llm = conflicts = 0

    for row in rows:
        sid, name = row["source_id"], row["name"]
        section = row["section_path"].rsplit("/", 1)[-1]
        values: dict[str, Value | None] = {}
        for attr in attrs:
            if attr.derive:
                continue
            value = attr.match(name, section)
            if value is None and attr.cfg.default is not None:
                value = attr.coerce(attr.cfg.default)
            values[attr.cfg.key] = value
        for attr in attrs:
            if attr.derive:
                assert attr.cfg.derive is not None
                src = to_cell(values.get(attr.cfg.derive.from_))
                values[attr.cfg.key] = next(
                    (canon for canon, rx in attr.derive if src and rx.search(src)), None
                )

        applicable = {a.cfg.key: _applies(a.cfg, values) for a in attrs}
        for attr in attrs:
            key = attr.cfg.key
            value = values[key]
            if not applicable[key]:
                values[key] = None
            elif value is not None and attr.cfg.allowed and to_cell(value) not in attr.cfg.allowed:
                report.append(_line(sid, key, "conflict", f"not allowed: {to_cell(value)}"))
                conflicts += 1
                values[key] = None

        for entry in fill_by_id.get(sid, []):
            attr = by_key[entry.key]
            if not applicable[entry.key]:
                raise CatalogBuildError(f"{cfg.slug}.fill: {sid}/{entry.key} does not apply")
            current = values[entry.key]
            new = attr.coerce(entry.value)
            if current is not None and not entry.override:
                if current != new:
                    report.append(
                        _line(sid, entry.key, "conflict", f"fill ignored, rule={to_cell(current)}")
                    )
                    conflicts += 1
                continue
            values[entry.key] = new
            detail = entry.note if current is None else f"override {to_cell(current)}: {entry.note}"
            report.append(_line(sid, entry.key, "filled_llm", detail))
            filled_llm += 1

        out = {col: row[col] for col in BASE_COLUMNS}
        for attr in attrs:
            key = attr.cfg.key
            out[attr.cfg.column] = to_cell(values[key])
            if applicable[key]:
                total[key] += 1
                if values[key] is not None:
                    filled[key] += 1
                else:
                    report.append(_line(sid, key, "missing", name))
        out_rows.append(out)

    coverage = {k: Coverage(filled[k], total[k]) for k in filled}
    report.sort(key=lambda r: (r["source_id"], r["key"], r["status"]))
    return out_rows, report, ExtractStats(len(out_rows), coverage, filled_llm, conflicts)


def _line(source_id: str, key: str, status: str, detail: str) -> dict[str, str]:
    return {"source_id": source_id, "key": key, "status": status, "detail": detail}


def category_slugs() -> list[str]:
    """Категории, для которых есть конфиг `config/categories/<slug>.yaml`."""
    return sorted(p.stem for p in CATEGORIES_DIR.glob("*.yaml") if not p.stem.endswith(".fill"))


def run_extract(
    base_dir: Path,
    final_dir: Path,
    reports_dir: Path,
    categories: list[str] | None = None,
) -> dict[str, ExtractStats]:
    """Пишет `<final_dir>/<slug>.csv`, `extract_<slug>.csv` и общий `coverage.csv`."""
    available = category_slugs()
    selected = available if categories is None else categories
    unknown = sorted(set(selected) - set(available))
    if unknown:
        raise CatalogBuildError(f"no category config for: {unknown}")

    stats: dict[str, ExtractStats] = {}
    for slug in selected:
        cfg = load_category(CATEGORIES_DIR / f"{slug}.yaml")
        fill = load_fill(CATEGORIES_DIR / f"{slug}.fill.yaml")
        base_path = base_dir / f"{slug}.csv"
        if not base_path.is_file():
            raise CatalogBuildError(f"{base_path} not found: run `prep` first")
        rows, report, result = extract_category(cfg, read_csv(base_path), fill)
        columns = BASE_COLUMNS + [a.column for a in cfg.attributes]
        write_csv(final_dir / f"{slug}.csv", columns, rows)
        write_csv(reports_dir / f"extract_{slug}.csv", REPORT_COLUMNS, report)
        stats[slug] = result

    _write_coverage(reports_dir / "coverage.csv", stats)
    return stats


def _write_coverage(path: Path, stats: dict[str, ExtractStats]) -> None:
    """Обновляет строки выбранных категорий, сохраняя строки остальных."""
    rows = [r for r in (read_csv(path) if path.is_file() else []) if r["category"] not in stats]
    for slug, result in stats.items():
        cfg = load_category(CATEGORIES_DIR / f"{slug}.yaml")
        for attr in cfg.attributes:
            cov = result.coverage[attr.key]
            rows.append(
                {
                    "category": slug,
                    "key": attr.key,
                    "agent_filterable": "true" if attr.agent_filterable else "false",
                    "filled": str(cov.filled),
                    "total": str(cov.total),
                    "share": f"{cov.share:.3f}",
                }
            )
    order = {slug: i for i, slug in enumerate(category_slugs())}
    rows.sort(key=lambda r: order.get(r["category"], len(order)))
    write_csv(path, COVERAGE_COLUMNS, rows)
