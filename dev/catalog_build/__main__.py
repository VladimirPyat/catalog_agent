"""CLI сборки каталога.

    python -m dev.catalog_build prep     [--profile 1sm] [--category SLUG] [--out-dir DIR]
    python -m dev.catalog_build extract  [--category SLUG] [--out-dir DIR]
    python -m dev.catalog_build build    [--profile 1sm] [--category SLUG] [--out-dir DIR]
    python -m dev.catalog_build import   [--category SLUG] [--missing keep|mark-deleted] [--csv-dir DIR] [--db-url URL]
    python -m dev.catalog_build taxonomy [--db-url URL] [--out-dir DIR]

`--out-dir DIR`: базовые CSV → `DIR/catalog_base/`, итоговые → `DIR/`, отчёты → `DIR/reports/`.
`import` и `taxonomy` работают с БД из `--db-url` (по умолчанию `DATABASE_URL`); схема
должна быть на последней ревизии (`uv run --locked alembic upgrade head`).
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from db.session import make_engine, make_session_factory

from . import (
    CATEGORIES_DIR,
    DEFAULT_BASE_DIR,
    DEFAULT_FINAL_DIR,
    DEFAULT_REPORTS_DIR,
    DEFAULT_TAXONOMY_DIR,
    PRICE_LIST_PROFILES_DIR,
    CatalogBuildError,
)
from .extract import ExtractStats, run_extract
from .importer import run_import
from .prep import PrepStats, run_prep
from .schemas import load_category, load_profile
from .taxonomy_build import build_taxonomy, write_taxonomy


@dataclass(frozen=True)
class OutDirs:
    base: Path
    final: Path
    reports: Path

    @classmethod
    def from_arg(cls, out_dir: Path | None) -> OutDirs:
        if out_dir is None:
            return cls(DEFAULT_BASE_DIR, DEFAULT_FINAL_DIR, DEFAULT_REPORTS_DIR)
        return cls(out_dir / "catalog_base", out_dir, out_dir / "reports")


def build(
    out: OutDirs, profile_name: str = "1sm", categories: list[str] | None = None
) -> tuple[dict[str, PrepStats], dict[str, ExtractStats]]:
    """prep + extract; используется CLI и тестами."""
    profile = load_profile(PRICE_LIST_PROFILES_DIR / f"{profile_name}.yaml")
    prep_stats = run_prep(profile, out.base, out.reports, categories)
    extract_stats = run_extract(out.base, out.final, out.reports, list(prep_stats))
    return prep_stats, extract_stats


def _print_prep(stats: dict[str, PrepStats]) -> None:
    for slug, s in stats.items():
        print(f"prep    {slug:<12} rows={s.rows:<4} excluded={s.excluded}")


def _print_extract(stats: dict[str, ExtractStats]) -> None:
    for slug, s in stats.items():
        cfg = load_category(CATEGORIES_DIR / f"{slug}.yaml")
        agent = [a.key for a in cfg.attributes if a.agent_filterable]
        worst = min(agent, key=lambda k: s.coverage[k].share) if agent else None
        tail = ""
        if worst is not None:
            cov = s.coverage[worst]
            tail = f" agent_min={worst} {cov.filled}/{cov.total}"
        print(
            f"extract {slug:<12} rows={s.rows:<4} filled_llm={s.filled_llm} "
            f"conflicts={s.conflicts}{tail}"
        )


def _run_import(args: argparse.Namespace) -> None:
    engine = make_engine(args.db_url)
    try:
        stats = run_import(engine, args.csv_dir, args.category, args.missing)
    finally:
        engine.dispose()
    for slug, s in stats.items():
        print(
            f"import  {slug:<12} rows={s.rows} inserted={s.inserted} updated={s.updated} "
            f"unchanged={s.unchanged} restored={s.restored} missing={len(s.missing)} "
            f"marked_deleted={s.marked_deleted} values={s.values}"
        )
        if s.missing and s.marked_deleted == 0:
            print(f"        {slug:<12} missing kept: {', '.join(s.missing)}")


def _run_taxonomy(args: argparse.Namespace) -> None:
    engine = make_engine(args.db_url)
    try:
        with make_session_factory(engine)() as session:
            data = build_taxonomy(session)
    finally:
        engine.dispose()
    path = write_taxonomy(data, args.out_dir)
    for cat in data["categories"]:
        print(
            f"taxonomy {cat['slug']:<12} attributes={len(cat['attributes'])} "
            f"card_attributes={len(cat['card_attributes'])} product_count={cat['product_count']}"
        )
    print(f"taxonomy written: {path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m dev.catalog_build")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prep", "extract", "build"):
        cmd = sub.add_parser(name)
        if name != "extract":
            cmd.add_argument("--profile", default="1sm")
        cmd.add_argument("--category", action="append", metavar="SLUG")
        cmd.add_argument("--out-dir", type=Path)
    imp = sub.add_parser("import")
    imp.add_argument("--category", action="append", metavar="SLUG")
    imp.add_argument("--missing", choices=("keep", "mark-deleted"), default="keep")
    imp.add_argument("--csv-dir", type=Path, default=DEFAULT_FINAL_DIR)
    imp.add_argument("--db-url")
    tax = sub.add_parser("taxonomy")
    tax.add_argument("--db-url")
    tax.add_argument("--out-dir", type=Path, default=DEFAULT_TAXONOMY_DIR)
    args = parser.parse_args(argv)

    try:
        if args.command == "import":
            _run_import(args)
        elif args.command == "taxonomy":
            _run_taxonomy(args)
        else:
            out = OutDirs.from_arg(args.out_dir)
            if args.command == "prep":
                profile = load_profile(PRICE_LIST_PROFILES_DIR / f"{args.profile}.yaml")
                _print_prep(run_prep(profile, out.base, out.reports, args.category))
            elif args.command == "extract":
                _print_extract(run_extract(out.base, out.final, out.reports, args.category))
            else:
                prep_stats, extract_stats = build(out, args.profile, args.category)
                _print_prep(prep_stats)
                _print_extract(extract_stats)
    except CatalogBuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
