"""Чтение/запись CSV датасета eval и gate validate / fill-oracle / freeze."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from catalog.lookup import skus_by_ids
from catalog.taxonomy import Taxonomy, validate_filters
from catalog.tools import ToolContext, run_tool
from core.settings import PROJECT_ROOT

from .oracle import (
    DEFAULT_CSV_DIR,
    OracleError,
    load_oracle,
    price_list_date_from_csv,
    product_names,
    run_sql,
    validate_sql,
)

DATASET_COLUMNS = [
    "case_id",
    "turn",
    "scenario",
    "group",
    "split",
    "source_type",
    "source_ref",
    "user_text",
    "exp_status",
    "exp_reason",
    "exp_disposition",
    "exp_category",
    "exp_filters",
    "exp_get_products",
    "exp_sql",
    "exp_count",
    "exp_skus",
    "notes",
]

DEFAULT_DRAFT = PROJECT_ROOT / "agent_docs" / "drafts" / "eval_dataset_v1_draft.csv"
DEFAULT_WORK_DIR = PROJECT_ROOT / "data" / "eval" / "work"
DEFAULT_DATASET_DIR = PROJECT_ROOT / "data" / "eval" / "dataset" / "v1"
MAX_RESULTS_DEFAULT = 10
MAX_TOO_MANY_DEFAULT = 25


@dataclass
class DatasetRow:
    """Одна строка датасета (один пользовательский ход)."""

    case_id: str
    turn: int
    scenario: str
    group: str
    split: str
    source_type: str
    source_ref: str
    user_text: str
    exp_status: str
    exp_reason: str
    exp_disposition: str
    exp_category: str
    exp_filters: dict[str, Any]
    exp_get_products: str
    exp_sql: str
    exp_count: int
    exp_skus: list[str]
    notes: str
    raw: dict[str, str] = field(default_factory=dict, repr=False)

    def is_search(self) -> bool:
        """Ход поиска: есть категория и статус results/clarify."""
        return bool(self.exp_category) and self.exp_status in {"results", "clarify"}

    def to_csv_row(self) -> dict[str, str]:
        """Сериализация в строку CSV."""
        return {
            "case_id": self.case_id,
            "turn": str(self.turn),
            "scenario": self.scenario,
            "group": self.group,
            "split": self.split,
            "source_type": self.source_type,
            "source_ref": self.source_ref,
            "user_text": self.user_text,
            "exp_status": self.exp_status,
            "exp_reason": self.exp_reason,
            "exp_disposition": self.exp_disposition,
            "exp_category": self.exp_category,
            "exp_filters": json.dumps(self.exp_filters, ensure_ascii=False, separators=(",", ":"))
            if self.exp_filters
            else "",
            "exp_get_products": self.exp_get_products,
            "exp_sql": self.exp_sql,
            "exp_count": str(self.exp_count),
            "exp_skus": ";".join(self.exp_skus),
            "notes": self.notes,
        }


@dataclass
class ValidationIssue:
    """Ошибка gate validate."""

    case_id: str
    turn: int
    message: str


def parse_skus(text: str) -> list[str]:
    """Разбор `exp_skus` (`a;b;c` → список, пустые отбрасываются)."""
    if not text or not str(text).strip():
        return []
    return [p for p in str(text).split(";") if p != ""]


def parse_filters(text: str) -> dict[str, Any]:
    """Разбор JSON-фильтров; пустая строка → `{}`."""
    raw = (text or "").strip()
    if not raw:
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"exp_filters must be a JSON object, got {type(data).__name__}")
    return data


def load_dataset(path: Path | str) -> list[DatasetRow]:
    """Читает CSV датасета в список строк."""
    file_path = Path(path)
    if not file_path.is_absolute():
        file_path = PROJECT_ROOT / file_path
    rows: list[DatasetRow] = []
    with file_path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError(f"dataset has no header: {file_path}")
        missing = [c for c in DATASET_COLUMNS if c not in reader.fieldnames]
        if missing:
            raise ValueError(f"dataset missing columns {missing}: {file_path}")
        for i, raw in enumerate(reader, start=2):
            try:
                filters = parse_filters(raw.get("exp_filters", ""))
                count_raw = (raw.get("exp_count") or "").strip()
                count = int(count_raw) if count_raw else 0
                rows.append(
                    DatasetRow(
                        case_id=str(raw.get("case_id", "")).strip(),
                        turn=int(str(raw.get("turn", "0")).strip() or "0"),
                        scenario=str(raw.get("scenario", "")).strip(),
                        group=str(raw.get("group", "")).strip(),
                        split=str(raw.get("split", "")).strip(),
                        source_type=str(raw.get("source_type", "")).strip(),
                        source_ref=str(raw.get("source_ref", "")).strip(),
                        user_text=raw.get("user_text", "") or "",
                        exp_status=str(raw.get("exp_status", "")).strip(),
                        exp_reason=str(raw.get("exp_reason", "")).strip(),
                        exp_disposition=str(raw.get("exp_disposition", "")).strip(),
                        exp_category=str(raw.get("exp_category", "")).strip(),
                        exp_filters=filters,
                        exp_get_products=str(raw.get("exp_get_products", "")).strip(),
                        exp_sql=(raw.get("exp_sql") or "").strip(),
                        exp_count=count,
                        exp_skus=parse_skus(raw.get("exp_skus", "") or ""),
                        notes=raw.get("notes", "") or "",
                        raw={k: (v if v is not None else "") for k, v in raw.items()},
                    )
                )
            except (ValueError, json.JSONDecodeError) as exc:
                raise ValueError(f"{file_path}:{i}: {exc}") from exc
    return rows


def write_dataset(path: Path | str, rows: list[DatasetRow]) -> Path:
    """Пишет CSV датасета (UTF-8)."""
    file_path = Path(path)
    if not file_path.is_absolute():
        file_path = PROJECT_ROOT / file_path
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with file_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=DATASET_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row.to_csv_row())
    return file_path


def file_sha256(path: Path | str) -> str:
    """SHA-256 файла (hex)."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_taxonomy_sha256(path: Path | str | None = None) -> str:
    """Читает `taxonomy.sha256` (первая строка)."""
    file_path = Path(path) if path is not None else PROJECT_ROOT / "data" / "taxonomy" / "taxonomy.sha256"
    if not file_path.is_absolute():
        file_path = PROJECT_ROOT / file_path
    return file_path.read_text(encoding="utf-8").strip().splitlines()[0].strip()


def fill_oracle(
    rows: list[DatasetRow],
    *,
    csv_dir: Path | str | None = None,
) -> list[DatasetRow]:
    """Заполняет `exp_count` / `exp_skus` из SQL-оракула для search-ходов."""
    conn = load_oracle(csv_dir)
    try:
        for row in rows:
            if not row.is_search():
                row.exp_count = 0
                row.exp_skus = []
                continue
            if not row.exp_sql:
                raise OracleError(f"{row.case_id}/t{row.turn}: search turn missing exp_sql")
            validate_sql(row.exp_sql)
            result = run_sql(conn, row.exp_sql)
            row.exp_count = result.count
            row.exp_skus = list(result.skus)
    finally:
        conn.close()
    return rows


def _executor_skus(
    tool_ctx: ToolContext,
    category: str,
    filters: dict[str, Any],
) -> list[str]:
    result = run_tool(
        "get_products",
        {"category": category, "filters": filters},
        tool_ctx,
    )
    if result.get("status") == "invalid":
        raise ValueError(f"executor invalid for {category}: {result.get('errors')}")
    ids = list(result.get("ids") or [])
    with tool_ctx.session_factory() as session:
        return skus_by_ids(session, ids)


def validate_dataset(
    rows: list[DatasetRow],
    tool_ctx: ToolContext,
    *,
    csv_dir: Path | str | None = None,
    max_results: int = MAX_RESULTS_DEFAULT,
    max_too_many: int = MAX_TOO_MANY_DEFAULT,
) -> list[ValidationIssue]:
    """Gate: фильтры валидны, executor SKU == SQL SKU, диапазоны count."""
    issues: list[ValidationIssue] = []
    tax: Taxonomy = tool_ctx.taxonomy
    conn = load_oracle(csv_dir)
    try:
        for row in rows:
            label = f"{row.case_id}/t{row.turn}"
            if not row.is_search():
                if row.exp_filters:
                    issues.append(ValidationIssue(row.case_id, row.turn, f"{label}: non-search has filters"))
                if row.exp_sql:
                    issues.append(ValidationIssue(row.case_id, row.turn, f"{label}: non-search has SQL"))
                continue
            if not row.exp_sql:
                issues.append(ValidationIssue(row.case_id, row.turn, f"{label}: missing exp_sql"))
                continue
            try:
                validate_sql(row.exp_sql)
                sql_result = run_sql(conn, row.exp_sql)
            except OracleError as exc:
                issues.append(ValidationIssue(row.case_id, row.turn, f"{label}: {exc}"))
                continue
            v = validate_filters(tax, row.exp_category, row.exp_filters)
            if not v.ok:
                issues.append(
                    ValidationIssue(
                        row.case_id,
                        row.turn,
                        f"{label}: invalid filters: {[e.model_dump() for e in v.errors]}",
                    )
                )
                continue
            applied: dict[str, Any] = dict(v.filters or {})
            try:
                exec_skus = set(_executor_skus(tool_ctx, row.exp_category, applied))
            except (ValueError, LookupError) as exc:
                issues.append(ValidationIssue(row.case_id, row.turn, f"{label}: executor: {exc}"))
                continue
            sql_skus = set(sql_result.skus)
            if exec_skus != sql_skus:
                only_exec = sorted(exec_skus - sql_skus)
                only_sql = sorted(sql_skus - exec_skus)
                issues.append(
                    ValidationIssue(
                        row.case_id,
                        row.turn,
                        f"{label}: executor≠SQL only_exec={only_exec[:8]} only_sql={only_sql[:8]} "
                        f"(n_exec={len(exec_skus)} n_sql={len(sql_skus)})",
                    )
                )
            # Prefer filled oracle count; also check band by SQL.
            count = sql_result.count
            reason = row.exp_reason
            status = row.exp_status
            if status == "results":
                if not (1 <= count <= max_results):
                    issues.append(
                        ValidationIssue(
                            row.case_id,
                            row.turn,
                            f"{label}: results count {count} not in 1..{max_results}",
                        )
                    )
                if row.exp_get_products != "yes":
                    issues.append(
                        ValidationIssue(row.case_id, row.turn, f"{label}: results must have exp_get_products=yes")
                    )
            elif status == "clarify" and reason == "too_many":
                if not (max_results < count <= max_too_many):
                    issues.append(
                        ValidationIssue(
                            row.case_id,
                            row.turn,
                            f"{label}: too_many count {count} not in {max_results + 1}..{max_too_many}",
                        )
                    )
                if row.exp_get_products != "no":
                    issues.append(
                        ValidationIssue(row.case_id, row.turn, f"{label}: too_many must have exp_get_products=no")
                    )
            elif status == "clarify" and reason == "empty":
                if count != 0:
                    issues.append(
                        ValidationIssue(row.case_id, row.turn, f"{label}: empty count {count} != 0")
                    )
                if row.exp_get_products != "no":
                    issues.append(
                        ValidationIssue(row.case_id, row.turn, f"{label}: empty must have exp_get_products=no")
                    )
            if row.exp_count and row.exp_count != count:
                issues.append(
                    ValidationIssue(
                        row.case_id,
                        row.turn,
                        f"{label}: exp_count {row.exp_count} != sql count {count}",
                    )
                )
            if row.exp_skus and set(row.exp_skus) != sql_skus:
                issues.append(
                    ValidationIssue(
                        row.case_id,
                        row.turn,
                        f"{label}: exp_skus differ from SQL set",
                    )
                )
    finally:
        conn.close()
    return issues


def write_review_sheet(
    rows: list[DatasetRow],
    path: Path | str,
    *,
    csv_dir: Path | str | None = None,
) -> Path:
    """Пишет review CSV: query, filters, SQL, count, имена товаров."""
    out = Path(path)
    if not out.is_absolute():
        out = PROJECT_ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    conn = load_oracle(csv_dir)
    fields = [
        "case_id",
        "turn",
        "group",
        "user_text",
        "exp_status",
        "exp_reason",
        "exp_category",
        "exp_filters",
        "exp_sql",
        "exp_count",
        "exp_skus",
        "product_names",
        "notes",
    ]
    try:
        with out.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            for row in rows:
                names = ""
                if row.is_search() and row.exp_skus:
                    try:
                        slug = validate_sql(row.exp_sql) if row.exp_sql else row.exp_category
                        names = " | ".join(product_names(conn, slug, row.exp_skus))
                    except OracleError:
                        names = ""
                writer.writerow(
                    {
                        "case_id": row.case_id,
                        "turn": row.turn,
                        "group": row.group,
                        "user_text": row.user_text,
                        "exp_status": row.exp_status,
                        "exp_reason": row.exp_reason,
                        "exp_category": row.exp_category,
                        "exp_filters": json.dumps(row.exp_filters, ensure_ascii=False)
                        if row.exp_filters
                        else "",
                        "exp_sql": row.exp_sql,
                        "exp_count": row.exp_count,
                        "exp_skus": ";".join(row.exp_skus),
                        "product_names": names,
                        "notes": row.notes,
                    }
                )
    finally:
        conn.close()
    return out


def freeze_dataset(
    rows: list[DatasetRow],
    *,
    out_dir: Path | str = DEFAULT_DATASET_DIR,
    version: str = "v1",
    taxonomy_sha256: str | None = None,
    price_list_date: str | None = None,
    reviewer: str = "",
    csv_dir: Path | str | None = None,
) -> tuple[Path, Path]:
    """Копирует валидированный CSV + manifest.json в `data/eval/dataset/<version>/`."""
    directory = Path(out_dir)
    if not directory.is_absolute():
        directory = PROJECT_ROOT / directory
    directory.mkdir(parents=True, exist_ok=True)
    csv_path = directory / f"dataset_{version}.csv"
    write_dataset(csv_path, rows)
    sha = file_sha256(csv_path)
    tax_hash = taxonomy_sha256 if taxonomy_sha256 is not None else read_taxonomy_sha256()
    pl_date = price_list_date if price_list_date is not None else price_list_date_from_csv(csv_dir or DEFAULT_CSV_DIR)
    cases = sorted({r.case_id for r in rows})
    manifest = {
        "version": version,
        "created": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cases": len(cases),
        "turns": len(rows),
        "sha256": sha,
        "price_list_date": pl_date,
        "taxonomy_sha256": tax_hash,
        "reviewer": reviewer,
        "review_date": datetime.now(UTC).strftime("%Y-%m-%d"),
    }
    manifest_path = directory / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return csv_path, manifest_path


def group_cases(rows: list[DatasetRow]) -> dict[str, list[DatasetRow]]:
    """Группировка строк по `case_id` (порядок turn сохраняется)."""
    grouped: dict[str, list[DatasetRow]] = defaultdict(list)
    for row in rows:
        grouped[row.case_id].append(row)
    for case_rows in grouped.values():
        case_rows.sort(key=lambda r: r.turn)
    return dict(grouped)


def copy_draft_to_work(
    draft: Path | str = DEFAULT_DRAFT,
    work_csv: Path | str | None = None,
) -> Path:
    """Копирует черновик в work-файл для fill-oracle / validate."""
    src = Path(draft)
    if not src.is_absolute():
        src = PROJECT_ROOT / src
    dest = Path(work_csv) if work_csv is not None else DEFAULT_WORK_DIR / "dataset_v1_work.csv"
    if not dest.is_absolute():
        dest = PROJECT_ROOT / dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return dest


def build_tool_context(
    *,
    database_url: str | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> ToolContext:
    """ToolContext с таксономией из БД (без импорта `api`)."""
    from catalog.filters import refresh_filters
    from db.session import make_engine, make_session_factory

    factory = session_factory or make_session_factory(make_engine(database_url))
    with factory() as session:
        taxonomy = refresh_filters(session)
    return ToolContext(session_factory=factory, taxonomy=taxonomy)


def executor_matched_ids(
    tool_ctx: ToolContext,
    category: str,
    filters: dict[str, Any],
) -> list[int]:
    """Все id по фильтрам без лимита (для retrieval set)."""
    result = run_tool(
        "get_products",
        {"category": category, "filters": filters},
        tool_ctx,
    )
    if result.get("status") == "invalid":
        return []
    return list(result.get("ids") or [])
