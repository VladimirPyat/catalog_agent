"""[T4-I3..I5] FakeLLM harness smoke, bundle preflight/import graph, e2e score."""

from __future__ import annotations

import ast
import csv
from pathlib import Path

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from catalog.filters import refresh_filters
from catalog.lookup import skus_by_ids
from catalog.tools import ToolContext, run_tool
from core.settings import PROJECT_ROOT
from dev.eval.bundle import preflight
from dev.eval.dataset import DEFAULT_DRAFT, load_dataset, write_dataset
from dev.eval.runner import append_turn_record, is_case_done, latest_attempts, load_turns_jsonl, run
from dev.eval.score import score_turn

FORBIDDEN_IMPORT_ROOTS = ("dev.catalog_build", "openpyxl", "alembic", "fastapi")
EVAL_ROOTS = [
    PROJECT_ROOT / "dev" / "eval",
    PROJECT_ROOT / "dev" / "colab_eval" / "catalog_agent" / "dev" / "eval",
]


def _engine_url(engine: Engine) -> str:
    return engine.url.render_as_string(hide_password=False).replace("%", "%%")


def _subset_csv(tmp_path: Path, case_ids: set[str]) -> Path:
    rows = [r for r in load_dataset(DEFAULT_DRAFT) if r.case_id in case_ids]
    assert len({r.case_id for r in rows}) == len(case_ids), case_ids
    path = tmp_path / "subset.csv"
    write_dataset(path, rows)
    return path


def _collect_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0] if "." not in alias.name else alias.name)
                # keep full module path prefixes
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names.add(node.module.split(".")[0])
    return names


def test_t4_i3_lookup_skus_match_csv_source_ids(ctx: ToolContext, session: Session) -> None:
    """[T4-I3] smoke: skus_by_ids on search ids equals CSV source_id (harness path)."""
    # Full lookup coverage is T1; here only catalog.lookup wiring used by eval.
    assert not (PROJECT_ROOT / "dev" / "eval" / "idmap.py").exists()
    filters = {"brand": {"$eq": "Palit"}, "gpu_model": {"$eq": "RTX 5070"}}
    result = run_tool("get_products", {"category": "gpu", "filters": filters}, ctx)
    assert result["status"] == "found", result
    ids = list(result["ids"] or [])
    assert ids
    skus = skus_by_ids(session, ids)
    assert len(skus) == len(ids)
    # Cross-check against draft gold for e014.
    gold = next(r for r in load_dataset(DEFAULT_DRAFT) if r.case_id == "e014")
    assert set(skus) == set(gold.exp_skus)


def test_t4_i4_bundle_preflight_and_import_graph() -> None:
    """[T4-I4] preflight DB=CSV + taxonomy hash; eval modules avoid heavy deps."""
    meta = preflight()
    assert meta["csv_counts"] == meta["db_counts"]
    assert meta["taxonomy_sha256"]

    offenders: list[str] = []
    for root in EVAL_ROOTS:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.py")):
            imports = _collect_imports(path)
            for forbidden in FORBIDDEN_IMPORT_ROOTS:
                if forbidden in imports or any(
                    imp == forbidden or imp.startswith(forbidden + ".") for imp in imports
                ):
                    offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{forbidden}")
    assert not offenders, f"forbidden imports in eval surface: {offenders}"


def test_t4_i5_fakellm_results_and_too_many(tmp_path: Path, engine: Engine) -> None:
    """[T4-I5] FakeLLM e2e: one results + one too_many → turns.jsonl + score pass."""
    dataset = _subset_csv(tmp_path, {"e014", "e031"})
    results_root = tmp_path / "results"
    stats = run(
        provider="fake",
        dataset_path=dataset,
        results_root=results_root,
        database_url=_engine_url(engine),
        fake=True,
        score_after=True,
        max_consecutive_errors=5,
    )
    assert stats.done == 2
    assert stats.errors == 0

    turns_path = results_root / "fake" / "label_playback" / "dual" / "v1" / "turns.jsonl"
    assert turns_path.is_file()
    records = load_turns_jsonl(turns_path)
    assert len(records) == 2
    latest = latest_attempts(records)
    assert is_case_done(latest["e014"]) and is_case_done(latest["e031"])

    rows_by_case = {r.case_id: r for r in load_dataset(dataset)}
    with sessionmaker(engine)() as session:
        tax = refresh_filters(session)

    for case_id in ("e014", "e031"):
        rec = latest[case_id]
        turn = (rec.get("turns") or [])[0]
        score = score_turn(rows_by_case[case_id], turn, tax=tax, max_ids=20)
        assert score.turn_pass is True, (case_id, score)
        assert score.set_ok is True
        if case_id == "e014":
            assert score.gp_ok is True and score.delivered_ok is True
            assert set(turn.get("delivered_skus") or []) == set(rows_by_case[case_id].exp_skus)
            # Lookup wiring: delivered/matched SKUs are source_id strings from catalog.lookup.
            assert all(isinstance(s, str) for s in (turn.get("matched_skus") or []))
        else:
            assert score.gp_ok is True
            assert turn.get("get_products_called") is False

    machine = turns_path.parent / "machine.csv"
    assert machine.is_file()
    with machine.open(encoding="utf-8", newline="") as fh:
        machine_rows = list(csv.DictReader(fh))
    by_id = {r["case_id"]: r for r in machine_rows}
    assert by_id["e014"]["turn_pass"] in {"1", "True", "true"}
    assert by_id["e031"]["turn_pass"] in {"1", "True", "true"}

    # Resume smoke: done cases skipped; append-only (pre-seeded error then retry).
    before = turns_path.read_bytes()
    append_turn_record(
        turns_path,
        {
            "case_id": "e014",
            "attempt": 2,
            "turns": [],
            "run_error": "forced_for_resume_test",
        },
    )
    # Mark latest e014 as error so runner retries; e031 stays done.
    stats2 = run(
        provider="fake",
        dataset_path=dataset,
        results_root=results_root,
        database_url=_engine_url(engine),
        fake=True,
        score_after=False,
        max_consecutive_errors=5,
    )
    after = turns_path.read_bytes()
    assert after.startswith(before) or before in after or len(after) > len(before)
    assert stats2.skipped >= 1  # e031 done
    assert stats2.done >= 1  # e014 retried
    records2 = load_turns_jsonl(turns_path)
    assert len(records2) >= 4  # original 2 + forced error + retry
