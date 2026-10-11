"""SQL-оракул над CSV каталога (in-memory SQLite, `source_id` как TEXT)."""

from __future__ import annotations

import csv
import re
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.settings import PROJECT_ROOT

DEFAULT_CSV_DIR = PROJECT_ROOT / "data" / "catalog_ready"
CATEGORY_SLUGS = ("cpu", "gpu", "motherboard", "ram", "storage")

_FORBIDDEN = re.compile(
    r"\b(ATTACH|PRAGMA|INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|REPLACE|VACUUM|INTO)\b",
    re.IGNORECASE,
)
_SELECT_RE = re.compile(
    r"^SELECT\s+source_id\s+FROM\s+([a-z][a-z0-9_]*)(\s+WHERE\b.+)?$",
    re.IGNORECASE | re.DOTALL,
)


class OracleError(ValueError):
    """Недопустимый SQL или ошибка загрузки CSV."""


@dataclass(frozen=True)
class OracleResult:
    """Результат одного `exp_sql`."""

    skus: list[str]
    count: int

    def joined(self) -> str:
        """`source_id` через `;` в отсортированном порядке."""
        return ";".join(self.skus)


def _is_true_false(value: str) -> bool:
    return value.lower() in {"true", "false"}


def _column_affinity(values: Iterable[str]) -> str:
    """TEXT | REAL | BOOL по непустым значениям столбца (source_id всегда TEXT снаружи)."""
    non_empty = [v for v in values if v != ""]
    if not non_empty:
        return "TEXT"
    if all(_is_true_false(v) for v in non_empty):
        return "BOOL"
    for v in non_empty:
        try:
            float(v)
        except ValueError:
            return "TEXT"
    return "REAL"


def _cell(value: str, affinity: str) -> Any:
    if value == "":
        return None
    if affinity == "BOOL":
        return 1 if value.lower() == "true" else 0
    if affinity == "REAL":
        return float(value)
    return value


def load_oracle(csv_dir: Path | str | None = None, slugs: Iterable[str] = CATEGORY_SLUGS) -> sqlite3.Connection:
    """Загружает `<slug>.csv` в таблицы in-memory SQLite; `source_id` — TEXT."""
    directory = Path(csv_dir) if csv_dir is not None else DEFAULT_CSV_DIR
    if not directory.is_absolute():
        directory = PROJECT_ROOT / directory
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    for slug in slugs:
        path = directory / f"{slug}.csv"
        if not path.is_file():
            raise OracleError(f"missing catalog CSV: {path}")
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None:
                raise OracleError(f"CSV has no header: {path}")
            columns = list(reader.fieldnames)
            if "source_id" not in columns:
                raise OracleError(f"CSV missing source_id: {path}")
            rows = list(reader)
        affinities: dict[str, str] = {}
        for col in columns:
            if col == "source_id":
                affinities[col] = "TEXT"
            else:
                affinities[col] = _column_affinity(r.get(col, "") for r in rows)
        col_defs = []
        for col in columns:
            sql_type = "TEXT" if affinities[col] == "TEXT" else "REAL"
            col_defs.append(f'"{col}" {sql_type}')
        # slug is from the fixed CATEGORY_SLUGS allowlist, not user input.
        conn.execute(f'CREATE TABLE "{slug}" ({", ".join(col_defs)})')
        placeholders = ", ".join("?" for _ in columns)
        insert = f'INSERT INTO "{slug}" VALUES ({placeholders})'  # nosec B608
        for row in rows:
            conn.execute(insert, [_cell(row.get(col, ""), affinities[col]) for col in columns])
    conn.commit()
    return conn


def validate_sql(sql: str, *, allowed_slugs: Iterable[str] = CATEGORY_SLUGS) -> str:
    """Проверяет, что SQL — один `SELECT source_id FROM <slug> …`; возвращает slug."""
    text = sql.strip()
    if not text:
        raise OracleError("empty SQL")
    if ";" in text:
        raise OracleError("multi-statement SQL is forbidden")
    if _FORBIDDEN.search(text):
        raise OracleError(f"forbidden keyword in SQL: {text!r}")
    match = _SELECT_RE.match(text)
    if match is None:
        raise OracleError(f"SQL shape rejected (want source_id from one category table): {text!r}")
    slug = match.group(1).lower()
    allowed = {s.lower() for s in allowed_slugs}
    if slug not in allowed:
        raise OracleError(f"unknown oracle table {slug!r}; allowed={sorted(allowed)}")
    return slug


def run_sql(conn: sqlite3.Connection, sql: str) -> OracleResult:
    """Выполняет разрешённый SELECT; `source_id` возвращается как str (ведущие нули сохраняются)."""
    validate_sql(sql)
    try:
        # Query text is gated by validate_sql (single SELECT, allowlisted table).
        cur = conn.execute(sql)
    except sqlite3.Error as exc:
        raise OracleError(f"oracle query failed: {exc}; text={sql!r}") from exc
    skus = sorted({str(row[0]) for row in cur.fetchall()})
    return OracleResult(skus=skus, count=len(skus))


def product_names(conn: sqlite3.Connection, slug: str, skus: Iterable[str]) -> list[str]:
    """Имена товаров из CSV-таблицы по списку SKU (порядок SKU)."""
    sku_list = list(skus)
    if not sku_list:
        return []
    # Keep TEXT binding; chunk to stay under SQLite variable limits.
    names_by_sku: dict[str, str] = {}
    chunk = 400
    for start in range(0, len(sku_list), chunk):
        part = sku_list[start : start + chunk]
        placeholders = ", ".join("?" for _ in part)
        # slug from CATEGORY_SLUGS / validate_sql; SKU values are bound parameters.
        q = f'SELECT source_id, name FROM "{slug}" WHERE source_id IN ({placeholders})'  # nosec B608
        for row in conn.execute(q, part):
            names_by_sku[str(row[0])] = str(row[1] or "")
    return [names_by_sku.get(sku, "") for sku in sku_list]


def csv_row_counts(csv_dir: Path | str | None = None, slugs: Iterable[str] = CATEGORY_SLUGS) -> dict[str, int]:
    """Число строк данных в каждом CSV (без заголовка)."""
    directory = Path(csv_dir) if csv_dir is not None else DEFAULT_CSV_DIR
    if not directory.is_absolute():
        directory = PROJECT_ROOT / directory
    out: dict[str, int] = {}
    for slug in slugs:
        path = directory / f"{slug}.csv"
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.reader(fh)
            next(reader, None)
            out[slug] = sum(1 for _ in reader)
    return out


def price_list_date_from_csv(csv_dir: Path | str | None = None, slug: str = "gpu") -> str:
    """Дата прайса из первой строки CSV (`price_list_date`)."""
    directory = Path(csv_dir) if csv_dir is not None else DEFAULT_CSV_DIR
    if not directory.is_absolute():
        directory = PROJECT_ROOT / directory
    path = directory / f"{slug}.csv"
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        row = next(reader, None)
    if row is None or not row.get("price_list_date"):
        raise OracleError(f"cannot read price_list_date from {path}")
    return str(row["price_list_date"])


def close_quietly(conn: sqlite3.Connection | None) -> None:
    """Закрыть соединение оракула."""
    if conn is not None:
        conn.close()


def table_slugs(conn: sqlite3.Connection) -> list[str]:
    """Имена таблиц в оракуле."""
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    return [str(r[0]) for r in rows]


def dump_sku_set(skus: Mapping[str, Any] | Iterable[str]) -> set[str]:
    """Нормализовать набор SKU к `set[str]`."""
    if isinstance(skus, Mapping):
        return {str(k) for k in skus}
    return {str(s) for s in skus}
