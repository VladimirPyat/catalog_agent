"""CLI: `uv run --locked python -m dev.eval <cmd>`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from core.settings import PROJECT_ROOT

from .bundle import build_bundle, check_bundle_files, preflight
from .dataset import (
    DEFAULT_DATASET_DIR,
    DEFAULT_DRAFT,
    DEFAULT_WORK_DIR,
    build_tool_context,
    copy_draft_to_work,
    fill_oracle,
    freeze_dataset,
    load_dataset,
    read_taxonomy_sha256,
    validate_dataset,
    write_dataset,
    write_review_sheet,
)
from .probe import (
    ALL_PROBE_PROVIDERS,
    format_model_lists,
    format_probe_table,
    list_models_many,
    probe_many,
)
from .providers import EVAL_PROVIDERS
from .runner import run, score_only


def _cmd_fill_oracle(args: argparse.Namespace) -> int:
    path = Path(args.dataset)
    rows = load_dataset(path)
    fill_oracle(rows, csv_dir=args.csv_dir)
    out = Path(args.out) if args.out else path
    write_dataset(out, rows)
    print(f"fill-oracle: wrote {out} ({len(rows)} turns)")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    rows = load_dataset(args.dataset)
    tool_ctx = build_tool_context(database_url=args.db_url)
    issues = validate_dataset(
        rows,
        tool_ctx,
        csv_dir=args.csv_dir,
        max_results=args.max_results,
        max_too_many=args.max_too_many,
    )
    if issues:
        for issue in issues:
            print(f"FAIL {issue.case_id}/t{issue.turn}: {issue.message}", file=sys.stderr)
        print(f"validate: {len(issues)} issue(s)", file=sys.stderr)
        return 1
    print(f"validate: OK ({len(rows)} turns)")
    return 0


def _cmd_review_sheet(args: argparse.Namespace) -> int:
    rows = load_dataset(args.dataset)
    out = Path(args.out) if args.out else DEFAULT_WORK_DIR / "review_v1.csv"
    path = write_review_sheet(rows, out, csv_dir=args.csv_dir)
    print(f"review-sheet: wrote {path}")
    return 0


def _cmd_freeze(args: argparse.Namespace) -> int:
    rows = load_dataset(args.dataset)
    tool_ctx = build_tool_context(database_url=args.db_url)
    issues = validate_dataset(rows, tool_ctx, csv_dir=args.csv_dir)
    if issues:
        for issue in issues:
            print(f"FAIL {issue.case_id}/t{issue.turn}: {issue.message}", file=sys.stderr)
        print("freeze: refused — validate failed", file=sys.stderr)
        return 1
    csv_path, manifest_path = freeze_dataset(
        rows,
        out_dir=args.out_dir,
        version=args.version,
        reviewer=args.reviewer,
        csv_dir=args.csv_dir,
    )
    print(f"freeze: {csv_path}")
    print(f"freeze: {manifest_path}")
    return 0


def _cmd_bundle(args: argparse.Namespace) -> int:
    try:
        root = build_bundle(
            out_dir=args.out,
            database_url=args.db_url,
            dataset_csv=args.dataset,
            skip_preflight=args.skip_preflight,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"bundle: {exc}", file=sys.stderr)
        return 1
    missing = check_bundle_files(root)
    if missing:
        print("bundle: missing after build:", file=sys.stderr)
        for m in missing:
            print(f"  {m}", file=sys.stderr)
        return 1
    meta = json.loads((root / "bundle_meta.json").read_text(encoding="utf-8"))
    print(f"bundle: {root}")
    print(f"bundle: dataset_status={meta.get('dataset_status')} git={meta.get('git_head', '')[:12]}")
    return 0


def _cmd_score(args: argparse.Namespace) -> int:
    out = score_only(
        turns_path=args.turns,
        dataset_path=args.dataset,
        out_dir=args.out,
        database_url=args.db_url,
        provider=args.provider or "",
        model=args.model or "",
        mode=args.mode or "",
        dataset_version=args.dataset_version,
        snapshot_id=args.snapshot_id or "",
        taxonomy_sha256=args.taxonomy_sha256,
    )
    print(f"score: wrote reports under {out}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    from core.settings import load_provider_keys_from_dotenv

    # Same as list-models / API startup: local .env keys without exporting secrets in the shell.
    if not args.fake and args.provider != "fake":
        load_provider_keys_from_dotenv()
    tax_hash = args.taxonomy_sha256
    if args.manifest:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        tax_hash = tax_hash or manifest.get("taxonomy_sha256")
    stats = run(
        provider=args.provider,
        dataset_path=args.dataset,
        results_root=args.results_root,
        model=args.model,
        mode=args.mode,
        dataset_version=args.dataset_version,
        database_url=args.db_url,
        max_consecutive_errors=args.max_consecutive_errors,
        taxonomy_sha256=tax_hash,
        taxonomy_sha_path=args.taxonomy_sha_path,
        snapshot_id=args.snapshot_id,
        fake=args.fake or args.provider == "fake",
        score_after=not args.no_score,
        inter_case_delay=args.inter_case_delay,
    )
    print(
        f"run: done={stats.done} skipped={stats.skipped} errors={stats.errors} "
        f"stopped_early={stats.stopped_early}"
    )
    return 1 if stats.stopped_early and stats.errors and not stats.done else 0


def _cmd_probe(args: argparse.Namespace) -> int:
    from core.settings import load_provider_keys_from_dotenv

    load_provider_keys_from_dotenv()
    providers = [p.strip() for p in args.providers.split(",") if p.strip()] or list(EVAL_PROVIDERS)
    results = probe_many(providers)
    print(format_probe_table(results))
    return 0 if all(r.models_ok or r.tool_call_ok for r in results) else 1


def _cmd_list_models(args: argparse.Namespace) -> int:
    """GET /models for each provider; loads known key names from .env if missing in env."""
    from core.settings import load_provider_keys_from_dotenv

    load_provider_keys_from_dotenv()
    providers = [p.strip() for p in args.providers.split(",") if p.strip()] or list(
        ALL_PROBE_PROVIDERS
    )
    substrings = [s.strip() for s in (args.filter or "").split(",") if s.strip()] or None
    results = list_models_many(providers)
    print(format_model_lists(results, substrings=substrings), end="")
    # Success if every provider with a key got a list (missing key is reported, not fatal for others).
    keyed = [r for r in results if r.key_present]
    if not keyed:
        print("list-models: no API keys present in environment", file=sys.stderr)
        return 1
    # Partial OK (e.g. geo-blocked OpenAI + working qwen): exit 0 if any list succeeded.
    if any(r.models_ok for r in keyed):
        failed = [r.provider for r in keyed if not r.models_ok]
        if failed:
            print(f"list-models: failed providers: {', '.join(failed)}", file=sys.stderr)
        return 0
    return 1


def _cmd_prepare_work(args: argparse.Namespace) -> int:
    """Copy draft → work, fill-oracle, validate, review-sheet (local dataset handoff)."""
    work = copy_draft_to_work(args.draft, args.work)
    rows = load_dataset(work)
    fill_oracle(rows, csv_dir=args.csv_dir)
    write_dataset(work, rows)
    tool_ctx = build_tool_context(database_url=args.db_url)
    issues = validate_dataset(rows, tool_ctx, csv_dir=args.csv_dir)
    review = write_review_sheet(rows, DEFAULT_WORK_DIR / "review_v1.csv", csv_dir=args.csv_dir)
    print(f"prepare-work: {work}")
    print(f"prepare-work: review={review}")
    print(f"prepare-work: taxonomy_sha256={read_taxonomy_sha256()}")
    if issues:
        for issue in issues:
            print(f"FAIL {issue.case_id}/t{issue.turn}: {issue.message}", file=sys.stderr)
        print(f"prepare-work: validate FAILED ({len(issues)} issues)", file=sys.stderr)
        return 1
    print("prepare-work: validate OK — review sheet ready; freeze after user ✅")
    return 0


def _cmd_preflight(args: argparse.Namespace) -> int:
    try:
        info = preflight(database_url=args.db_url)
    except Exception as exc:  # noqa: BLE001
        print(f"preflight: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Аргументы CLI `dev.eval`."""
    parser = argparse.ArgumentParser(prog="python -m dev.eval", description="Catalog agent eval harness")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("fill-oracle", help="Fill exp_count / exp_skus from SQL oracle")
    p.add_argument("--dataset", required=True)
    p.add_argument("--out", default=None)
    p.add_argument("--csv-dir", default=None)
    p.set_defaults(func=_cmd_fill_oracle)

    p = sub.add_parser("validate", help="Gate: filters + executor==SQL + count bands")
    p.add_argument("--dataset", required=True)
    p.add_argument("--csv-dir", default=None)
    p.add_argument("--db-url", default=None)
    p.add_argument("--max-results", type=int, default=10)
    p.add_argument("--max-too-many", type=int, default=25)
    p.set_defaults(func=_cmd_validate)

    p = sub.add_parser("review-sheet", help="Write human review CSV")
    p.add_argument("--dataset", required=True)
    p.add_argument("--out", default=None)
    p.add_argument("--csv-dir", default=None)
    p.set_defaults(func=_cmd_review_sheet)

    p = sub.add_parser("freeze", help="Freeze validated dataset + manifest")
    p.add_argument("--dataset", required=True)
    p.add_argument("--out-dir", default=str(DEFAULT_DATASET_DIR))
    p.add_argument("--version", default="v1")
    p.add_argument("--reviewer", default="")
    p.add_argument("--csv-dir", default=None)
    p.add_argument("--db-url", default=None)
    p.set_defaults(func=_cmd_freeze)

    p = sub.add_parser("bundle", help="Build Colab catalog_agent/ folder")
    p.add_argument("--out", default=None)
    p.add_argument("--db-url", default=None)
    p.add_argument("--dataset", default=None)
    p.add_argument("--skip-preflight", action="store_true")
    p.set_defaults(func=_cmd_bundle)

    p = sub.add_parser("score", help="Regenerate reports from turns.jsonl")
    p.add_argument("--turns", required=True)
    p.add_argument("--dataset", required=True)
    p.add_argument("--out", default=None)
    p.add_argument("--db-url", default=None)
    p.add_argument("--provider", default="")
    p.add_argument("--model", default="")
    p.add_argument("--mode", default="", choices=["", "dual", "single"])
    p.add_argument("--dataset-version", default="v1")
    p.add_argument("--snapshot-id", default="")
    p.add_argument("--taxonomy-sha256", default=None)
    p.set_defaults(func=_cmd_score)

    p = sub.add_parser("run", help="Run eval (provider or --fake)")
    p.add_argument("--provider", default="fake")
    p.add_argument("--model", default=None)
    p.add_argument(
        "--mode",
        default=None,
        choices=["dual", "single"],
        help="Override config/agent.yaml mode (dual=classify+search, single=one ReAct loop)",
    )
    p.add_argument("--dataset", required=True)
    p.add_argument("--results-root", default=str(PROJECT_ROOT / "data" / "eval" / "results"))
    p.add_argument("--dataset-version", default="v1")
    p.add_argument("--db-url", default=None)
    p.add_argument("--max-consecutive-errors", type=int, default=3)
    p.add_argument("--taxonomy-sha256", default=None)
    p.add_argument("--taxonomy-sha-path", default=None)
    p.add_argument("--manifest", default=None)
    p.add_argument("--snapshot-id", default="")
    p.add_argument("--fake", action="store_true")
    p.add_argument("--no-score", action="store_true")
    p.add_argument(
        "--inter-case-delay",
        type=float,
        default=0.0,
        help="Seconds to sleep before each non-skipped case (free-tier pacing)",
    )
    p.set_defaults(func=_cmd_run)

    p = sub.add_parser("probe", help="Probe LLM providers (needs keys + network)")
    p.add_argument("--providers", default=",".join(EVAL_PROVIDERS))
    p.set_defaults(func=_cmd_probe)

    p = sub.add_parser(
        "list-models",
        help="List /models for providers (loads keys from .env; never prints key values)",
    )
    p.add_argument(
        "--providers",
        default=",".join(ALL_PROBE_PROVIDERS),
        help="Comma-separated provider names (default: openai,nvidia,gemini,qwen)",
    )
    p.add_argument(
        "--filter",
        default="",
        help="Comma-separated id substrings (e.g. flash,turbo,lite) — case-insensitive",
    )
    p.set_defaults(func=_cmd_list_models)

    p = sub.add_parser("prepare-work", help="Draft→work + fill-oracle + validate + review-sheet")
    p.add_argument("--draft", default=str(DEFAULT_DRAFT))
    p.add_argument("--work", default=str(DEFAULT_WORK_DIR / "dataset_v1_work.csv"))
    p.add_argument("--csv-dir", default=None)
    p.add_argument("--db-url", default=None)
    p.set_defaults(func=_cmd_prepare_work)

    p = sub.add_parser("preflight", help="DB counts vs CSV + taxonomy hash")
    p.add_argument("--db-url", default=None)
    p.set_defaults(func=_cmd_preflight)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
