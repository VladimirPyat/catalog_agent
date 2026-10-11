"""Отчёты machine.csv / human.csv / summary.md / run_meta.json из turns.jsonl."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from catalog.taxonomy import Taxonomy
from core.settings import PROJECT_ROOT

from .dataset import DatasetRow, file_sha256, group_cases
from .runner import is_case_done, latest_attempts, load_turns_jsonl, score_case_record
from .score import TurnScore, dumps_filters


def write_reports(
    *,
    turns_path: Path,
    dataset_rows: list[DatasetRow],
    out_dir: Path,
    tax: Taxonomy,
    max_ids: int,
    provider: str,
    model: str,
    dataset_version: str,
    snapshot_id: str,
    taxonomy_sha256: str,
    mode: str = "",
) -> None:
    """Перегенерировать производные файлы из turns.jsonl (latest attempt)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    records = load_turns_jsonl(turns_path)
    latest = latest_attempts(records)
    cases = group_cases(dataset_rows)
    expected_by_key = {(r.case_id, r.turn): r for r in dataset_rows}
    resolved_mode = mode or next(
        (str(r.get("mode") or "") for r in latest.values() if r.get("mode")),
        "",
    )

    machine_rows: list[dict[str, Any]] = []
    human_rows: list[dict[str, Any]] = []
    scores_by_case: dict[str, list[TurnScore]] = {}
    disagreements: list[str] = []

    for case_id, case_rows in cases.items():
        rec = latest.get(case_id)
        if rec is None:
            continue
        scores = score_case_record(case_rows, rec, tax=tax, max_ids=max_ids)
        scores_by_case[case_id] = scores
        turns_by_n = {int(t["turn"]): t for t in rec.get("turns") or []}
        case_latency = rec.get("latency_ms")
        case_tokens = rec.get("tokens") or {}
        for score, row in zip(scores, case_rows, strict=True):
            actual = turns_by_n.get(row.turn, {})
            reply = actual.get("reply") or {}
            clf = actual.get("classifier") or {}
            if score.disagreement:
                disagreements.append(f"{case_id}/t{row.turn}")
            machine_rows.append(
                {
                    "case_id": case_id,
                    "turn": row.turn,
                    "group": row.group,
                    "mode": resolved_mode or rec.get("mode") or "",
                    "exp_status": row.exp_status,
                    "act_status": reply.get("status", ""),
                    "exp_reason": row.exp_reason,
                    "act_reason": reply.get("reason") or "",
                    "exp_disposition": row.exp_disposition,
                    "act_disposition": (clf.get("disposition") or "") if clf else "",
                    "exp_category": row.exp_category,
                    "act_category": reply.get("category") or "",
                    "exp_filters": dumps_filters(row.exp_filters),
                    "act_filters": dumps_filters(reply.get("applied")),
                    "filters_ok": _tri(score.filters_ok),
                    "filter_key_precision": _num(score.filter_key_precision),
                    "filter_key_recall": _num(score.filter_key_recall),
                    "gp_ok": _tri(score.gp_ok),
                    "set_ok": _tri(score.set_ok),
                    "jaccard": _num(score.jaccard),
                    "precision": _num(score.precision),
                    "recall": _num(score.recall),
                    "delivered_ok": _tri(score.delivered_ok),
                    "turn_pass": "1" if score.turn_pass else "0",
                    "run_error": score.run_error or rec.get("run_error") or "",
                    "status_ok": _tri(score.status_ok),
                    "classifier_ok": _tri(score.classifier_ok),
                    "case_latency_ms": "" if case_latency is None else str(case_latency),
                    "case_input_tokens": str(case_tokens.get("input_tokens") or ""),
                    "case_output_tokens": str(case_tokens.get("output_tokens") or ""),
                }
            )
            human_rows.extend(_human_rows(row, actual, reply))

    _write_csv(
        out_dir / "machine.csv",
        machine_rows,
        fieldnames=[
            "case_id",
            "turn",
            "group",
            "mode",
            "exp_status",
            "act_status",
            "exp_reason",
            "act_reason",
            "exp_disposition",
            "act_disposition",
            "exp_category",
            "act_category",
            "exp_filters",
            "act_filters",
            "status_ok",
            "classifier_ok",
            "filters_ok",
            "filter_key_precision",
            "filter_key_recall",
            "gp_ok",
            "set_ok",
            "jaccard",
            "precision",
            "recall",
            "delivered_ok",
            "turn_pass",
            "run_error",
            "case_latency_ms",
            "case_input_tokens",
            "case_output_tokens",
        ],
    )
    _write_csv(
        out_dir / "human.csv",
        human_rows,
        fieldnames=[
            "case_id",
            "turn",
            "user_text",
            "status",
            "reason",
            "message",
            "applied",
            "count",
            "rank",
            "source_id",
            "name",
            "price",
            "availability",
            "in_expected",
        ],
    )

    summary = _build_summary(
        scores_by_case=scores_by_case,
        cases=cases,
        latest=latest,
        disagreements=disagreements,
        provider=provider,
        model=model,
        mode=resolved_mode,
        dataset_version=dataset_version,
        snapshot_id=snapshot_id,
        taxonomy_sha256=taxonomy_sha256,
        turns_path=turns_path,
        expected_by_key=expected_by_key,
    )
    (out_dir / "summary.md").write_text(summary["markdown"], encoding="utf-8")
    (out_dir / "run_meta.json").write_text(
        json.dumps(summary["meta"], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _human_rows(row: DatasetRow, actual: dict[str, Any], reply: dict[str, Any]) -> list[dict[str, Any]]:
    expected = set(row.exp_skus)
    lines = list(actual.get("product_lines") or [])
    matched_skus = list(actual.get("matched_skus") or [])
    # Prefer full matched set for search (capped 25); fall back to delivered product_lines.
    rows: list[dict[str, Any]] = []
    base = {
        "case_id": row.case_id,
        "turn": row.turn,
        "user_text": row.user_text,
        "status": reply.get("status", ""),
        "reason": reply.get("reason") or "",
        "message": reply.get("message") or "",
        "applied": dumps_filters(reply.get("applied")),
        "count": reply.get("count") if reply.get("count") is not None else "",
    }
    if lines:
        for rank, prod in enumerate(lines[:25], start=1):
            sku = str(prod.get("source_id", ""))
            rows.append(
                {
                    **base,
                    "rank": rank,
                    "source_id": sku,
                    "name": prod.get("name", ""),
                    "price": prod.get("price", ""),
                    "availability": prod.get("availability", ""),
                    "in_expected": "1" if sku in expected else "0",
                }
            )
        return rows
    if matched_skus:
        for rank, sku in enumerate(matched_skus[:25], start=1):
            rows.append(
                {
                    **base,
                    "rank": rank,
                    "source_id": sku,
                    "name": "",
                    "price": "",
                    "availability": "",
                    "in_expected": "1" if sku in expected else "0",
                }
            )
        return rows
    rows.append(
        {
            **base,
            "rank": "",
            "source_id": "",
            "name": "",
            "price": "",
            "availability": "",
            "in_expected": "",
        }
    )
    return rows


def _build_summary(
    *,
    scores_by_case: dict[str, list[TurnScore]],
    cases: dict[str, list[DatasetRow]],
    latest: dict[str, dict[str, Any]],
    disagreements: list[str],
    provider: str,
    model: str,
    mode: str,
    dataset_version: str,
    snapshot_id: str,
    taxonomy_sha256: str,
    turns_path: Path,
    expected_by_key: dict[tuple[str, int], DatasetRow],
) -> dict[str, Any]:
    _ = expected_by_key
    all_scores: list[TurnScore] = []
    for scores in scores_by_case.values():
        all_scores.extend(scores)

    def rate(attr: str) -> float | None:
        vals = [getattr(s, attr) for s in all_scores if getattr(s, attr) is not None and not s.run_error]
        if not vals:
            return None
        return sum(1 for v in vals if v) / len(vals)

    case_pass = 0
    case_total = 0
    for case_id, scores in scores_by_case.items():
        if not is_case_done(latest.get(case_id)):
            continue
        case_total += 1
        if scores and all(s.turn_pass for s in scores):
            case_pass += 1

    run_errors = sum(1 for r in latest.values() if r.get("run_error"))
    latencies = sorted(
        int(r["latency_ms"])
        for r in latest.values()
        if not r.get("run_error") and r.get("latency_ms") is not None
    )
    lat_stats = _latency_stats(latencies)
    token_in = [
        int((r.get("tokens") or {}).get("input_tokens") or 0)
        for r in latest.values()
        if not r.get("run_error")
    ]
    token_out = [
        int((r.get("tokens") or {}).get("output_tokens") or 0)
        for r in latest.values()
        if not r.get("run_error")
    ]

    by_group: dict[str, list[TurnScore]] = defaultdict(list)
    by_cat: dict[str, list[TurnScore]] = defaultdict(list)
    for case_id, scores in scores_by_case.items():
        for score, row in zip(scores, cases[case_id], strict=True):
            by_group[row.group].append(score)
            if row.exp_category:
                by_cat[row.exp_category].append(score)

    meta = {
        "provider": provider,
        "model": model,
        "mode": mode,
        "dataset_version": dataset_version,
        "snapshot_id": snapshot_id,
        "taxonomy_sha256": taxonomy_sha256,
        "turns_sha256": file_sha256(turns_path) if turns_path.is_file() else "",
        "status_accuracy": rate("status_ok"),
        "classifier_accuracy": rate("classifier_ok"),
        "filters_exact": rate("filters_ok"),
        "gp_ok": rate("gp_ok"),
        "set_exact": rate("set_ok"),
        "case_pass_rate": (case_pass / case_total) if case_total else None,
        "case_pass": case_pass,
        "case_total": case_total,
        "run_error_count": run_errors,
        "disagreements": disagreements,
        "mean_jaccard": _mean([s.jaccard for s in all_scores if s.jaccard is not None and not s.run_error]),
        "latency_ms": lat_stats,
        "mean_input_tokens": _mean([float(v) for v in token_in]) if token_in else None,
        "mean_output_tokens": _mean([float(v) for v in token_out]) if token_out else None,
    }

    def as_rate(key: str) -> float | None:
        value = meta[key]
        return float(value) if isinstance(value, int | float) else None

    mode_label = mode or "n/a"
    lines = [
        f"# Eval summary — {provider} / {model} / {mode_label} / {dataset_version}",
        "",
        f"- snapshot: `{snapshot_id}`",
        f"- mode: `{mode_label}` (dual = classify+search, single = one ReAct loop)",
        f"- taxonomy_sha256: `{taxonomy_sha256}`",
        f"- status accuracy: {_pct(as_rate('status_accuracy'))}",
        f"- classifier accuracy: {_pct(as_rate('classifier_accuracy'))}",
        f"- filter exact-match: {_pct(as_rate('filters_exact'))}",
        f"- get_products ok: {_pct(as_rate('gp_ok'))}",
        f"- retrieval set exact: {_pct(as_rate('set_exact'))}",
        f"- mean Jaccard: {_pct(as_rate('mean_jaccard'))}",
        f"- case pass: {case_pass}/{case_total} ({_pct(as_rate('case_pass_rate'))})",
        f"- run_error count: {run_errors}",
        f"- latency per case (ms): n={lat_stats['n']} mean={lat_stats['mean']} "
        f"p50={lat_stats['p50']} p95={lat_stats['p95']} max={lat_stats['max']}",
        f"- mean tokens / case: in={_fmt_num(as_rate('mean_input_tokens'))} "
        f"out={_fmt_num(as_rate('mean_output_tokens'))}",
        "",
        "## By group",
        "",
    ]
    for group in sorted(by_group):
        gs = by_group[group]
        passed = sum(1 for s in gs if s.turn_pass and not s.run_error)
        scored = sum(1 for s in gs if not s.run_error)
        lines.append(f"- `{group}`: {passed}/{scored} turns pass")
    lines.extend(["", "## By category", ""])
    for cat in sorted(by_cat):
        cs = by_cat[cat]
        passed = sum(1 for s in cs if s.turn_pass and not s.run_error)
        scored = sum(1 for s in cs if not s.run_error)
        lines.append(f"- `{cat}`: {passed}/{scored} turns pass")
    lines.extend(["", "## Tool vs retrieval disagreements", ""])
    if disagreements:
        for item in disagreements:
            lines.append(f"- {item}")
    else:
        lines.append("- (none)")
    lines.append("")
    return {"markdown": "\n".join(lines), "meta": meta}


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def _tri(value: bool | None) -> str:
    if value is None:
        return ""
    return "1" if value else "0"


def _num(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:.4f}"


def _mean(values: list[float | None]) -> float | None:
    clean = [v for v in values if v is not None]
    if not clean:
        return None
    return sum(clean) / len(clean)


def _pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{100.0 * value:.1f}%"


def _fmt_num(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1f}"


def _latency_stats(sorted_ms: list[int]) -> dict[str, int | None]:
    """Mean / p50 / p95 / max for case wall-clock latency (already sorted ascending)."""
    if not sorted_ms:
        return {"n": 0, "mean": None, "p50": None, "p95": None, "max": None}
    n = len(sorted_ms)
    mean = int(round(sum(sorted_ms) / n))

    def pct(p: float) -> int:
        if n == 1:
            return sorted_ms[0]
        idx = min(n - 1, max(0, int(round(p * (n - 1)))))
        return sorted_ms[idx]

    return {
        "n": n,
        "mean": mean,
        "p50": pct(0.50),
        "p95": pct(0.95),
        "max": sorted_ms[-1],
    }


def load_manifest(path: Path | str) -> dict[str, Any]:
    """Читает manifest.json датасета."""
    file_path = Path(path)
    if not file_path.is_absolute():
        file_path = PROJECT_ROOT / file_path
    return json.loads(file_path.read_text(encoding="utf-8"))
