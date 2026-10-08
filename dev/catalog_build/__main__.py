"""CLI сборки каталога.

    python -m dev.catalog_build prep    [--profile 1sm] [--category SLUG] [--out-dir DIR]
    python -m dev.catalog_build extract [--category SLUG] [--out-dir DIR]
    python -m dev.catalog_build build   [--profile 1sm] [--category SLUG] [--out-dir DIR]

`--out-dir DIR`: базовые CSV → `DIR/catalog_base/`, итоговые → `DIR/`, отчёты → `DIR/reports/`.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from . import (
    CATEGORIES_DIR,
    DEFAULT_BASE_DIR,
    DEFAULT_FINAL_DIR,
    DEFAULT_REPORTS_DIR,
    PRICE_LIST_PROFILES_DIR,
    CatalogBuildError,
)
from .extract import ExtractStats, run_extract
from .prep import PrepStats, run_prep
from .schemas import load_category, load_profile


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m dev.catalog_build")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prep", "extract", "build"):
        cmd = sub.add_parser(name)
        if name != "extract":
            cmd.add_argument("--profile", default="1sm")
        cmd.add_argument("--category", action="append", metavar="SLUG")
        cmd.add_argument("--out-dir", type=Path)
    args = parser.parse_args(argv)
    out = OutDirs.from_arg(args.out_dir)

    try:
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
