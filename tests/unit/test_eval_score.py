"""[T4-U2..U4] Canonical filters, scorer rules, mutation operators."""

from __future__ import annotations

from typing import Any

import pytest
from tests.unit.agent_testlib import mini_taxonomy

from catalog.taxonomy import Taxonomy
from dev.eval.dataset import DatasetRow
from dev.eval.score import (
    MutationKind,
    canonicalize_filters,
    filters_equal,
    mutate_actual,
    mutate_expected,
    mutation_should_fail,
    score_turn,
    scoring_form,
)


def _row(**overrides: Any) -> DatasetRow:
    base: dict[str, Any] = {
        "case_id": "e900",
        "turn": 1,
        "scenario": "S7",
        "group": "results",
        "split": "dev",
        "source_type": "derived",
        "source_ref": "",
        "user_text": "test",
        "exp_status": "results",
        "exp_reason": "",
        "exp_disposition": "ok",
        "exp_category": "gpu",
        "exp_filters": {"brand": {"$eq": "Palit"}, "gpu_model": {"$eq": "RTX 5070"}},
        "exp_get_products": "yes",
        "exp_sql": "SELECT source_id FROM gpu WHERE brand='Palit'",
        "exp_count": 2,
        "exp_skus": ["116777", "118407"],
        "notes": "",
    }
    base.update(overrides)
    return DatasetRow(**base)


def _actual_ok(row: DatasetRow, *, tax: Taxonomy | None = None) -> dict[str, Any]:
    _ = tax
    return {
        "reply": {
            "status": row.exp_status,
            "reason": row.exp_reason or "",
            "category": row.exp_category,
            "applied": dict(row.exp_filters),
            "count": row.exp_count,
        },
        "classifier": {
            "disposition": row.exp_disposition,
            "category": row.exp_category,
        },
        "get_products_called": row.exp_get_products == "yes",
        "matched_skus": list(row.exp_skus),
        "delivered_skus": list(row.exp_skus),
    }


def test_t4_u2_canonical_filters_in_eq_and_floats() -> None:
    """[T4-U2] $in singleton ≡ $eq; $in set equality; numbers as float."""
    assert scoring_form({"brand": {"$in": ["Intel"]}}) == scoring_form({"brand": {"$eq": "Intel"}})
    left = scoring_form({"brand": {"$in": ["AMD", "Intel"]}})
    right = scoring_form({"brand": {"$in": ["Intel", "AMD"]}})
    assert left == right
    assert left["brand"]["$in"] == frozenset({"AMD", "Intel"})
    assert scoring_form({"price": {"$gte": 100, "$lte": 200}}) == {
        "price": {"$gte": 100.0, "$lte": 200.0}
    }

    tax = mini_taxonomy()
    assert filters_equal(
        tax,
        "cpu",
        {"brand": {"$in": ["Intel"]}},
        {"brand": {"$eq": "Intel"}},
    )
    assert canonicalize_filters(tax, "cpu", {"brand": {"$in": ["Intel", "AMD"]}}) == scoring_form(
        {"brand": {"$in": ["AMD", "Intel"]}}
    )


def test_t4_u3_scorer_rules_pass_and_fail() -> None:
    """[T4-U3] status / classifier / filters / gp / set / delivered rules."""
    tax = mini_taxonomy()
    # Mini tax has brand/price only — use brand filters for this unit check.
    row = _row(
        exp_category="cpu",
        exp_filters={"brand": {"$eq": "Intel"}},
        exp_skus=["a", "b"],
        exp_count=2,
    )
    actual = _actual_ok(row)
    score = score_turn(row, actual, tax=tax, max_ids=20)
    assert score.status_ok is True
    assert score.classifier_ok is True
    assert score.filters_ok is True
    assert score.gp_ok is True
    assert score.set_ok is True
    assert score.delivered_ok is True
    assert score.turn_pass is True

    bad_status = _actual_ok(row)
    bad_status["reply"]["status"] = "clarify"
    bad_status["reply"]["reason"] = "too_many"
    assert score_turn(row, bad_status, tax=tax).status_ok is False

    bad_clf = _actual_ok(row)
    bad_clf["classifier"]["disposition"] = "out_of_scope"
    assert score_turn(row, bad_clf, tax=tax).classifier_ok is False

    bad_filt = _actual_ok(row)
    bad_filt["reply"]["applied"] = {"brand": {"$eq": "AMD"}}
    assert score_turn(row, bad_filt, tax=tax).filters_ok is False

    bad_gp = _actual_ok(row)
    bad_gp["get_products_called"] = False
    assert score_turn(row, bad_gp, tax=tax).gp_ok is False

    bad_set = _actual_ok(row)
    bad_set["matched_skus"] = ["a"]
    assert score_turn(row, bad_set, tax=tax).set_ok is False

    bad_del = _actual_ok(row)
    bad_del["delivered_skus"] = ["a", "extra"]
    assert score_turn(row, bad_del, tax=tax).delivered_ok is False

    # too_many: gp must be false; delivered_ok not applicable
    tm = _row(
        case_id="e901",
        group="too_many",
        exp_status="clarify",
        exp_reason="too_many",
        exp_category="cpu",
        exp_filters={"brand": {"$eq": "Intel"}},
        exp_get_products="no",
        exp_count=15,
        exp_skus=[f"s{i}" for i in range(15)],
    )
    tm_actual = _actual_ok(tm)
    tm_actual["get_products_called"] = False
    tm_actual["delivered_skus"] = []
    tm_score = score_turn(tm, tm_actual, tax=tax)
    assert tm_score.gp_ok is True
    assert tm_score.delivered_ok is None
    assert tm_score.turn_pass is True


@pytest.mark.parametrize(
    "kind",
    [
        "drop_filter",
        "replace_filter_value",
        "change_category",
        "change_status",
        "change_reason",
        "flip_get_products",
        "remove_sku",
        "add_sku",
    ],
)
def test_t4_u4_mutation_flips_matching_check(kind: MutationKind) -> None:
    """[T4-U4] each mutation flips the mapped check; unmutated fixture passes."""
    tax = mini_taxonomy()
    row = _row(
        exp_category="cpu",
        exp_filters={"brand": {"$eq": "Intel"}},
        exp_skus=["a", "b", "c"],
        exp_count=3,
        exp_reason="",
    )
    actual = _actual_ok(row)
    clean = score_turn(row, actual, tax=tax)
    assert clean.turn_pass is True, clean

    check = mutation_should_fail(kind)
    mut_exp = mutate_expected(row, kind)
    score_exp = score_turn(mut_exp, actual, tax=tax)
    assert getattr(score_exp, check) is False, (kind, "mutate_expected", score_exp)

    mut_act = mutate_actual(actual, kind)
    score_act = score_turn(row, mut_act, tax=tax)
    assert getattr(score_act, check) is False, (kind, "mutate_actual", score_act)
