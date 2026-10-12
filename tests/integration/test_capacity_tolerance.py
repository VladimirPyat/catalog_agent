"""[S4-TICKET/capacity-tolerance] Storage capacity: 1000 ≈ 1024, 500 ≈ 512 … on the real-price-list DB.

Expectations come from the CSV oracle and the hand-listed pairs below (user decision 2026-10-11),
never from `catalog.equivalents` itself — a wrong pair in the table must turn a test red.
"""

from __future__ import annotations

from typing import Any

import pytest
from catalog_testlib import db_ids, oracle, oracle_values
from sqlalchemy import Engine

from catalog.equivalents import CAPACITY_PAIRS, EQUIVALENT_PAIRS, equivalent_numbers
from catalog.query import _widen
from catalog.tools import ToolContext, run_tool

PAIRS: tuple[tuple[float, float], ...] = ((250, 256), (500, 512), (1000, 1024), (2000, 2048), (4000, 4096))
PARTNER = dict(PAIRS) | {b: a for a, b in PAIRS}


def _run(ctx: ToolContext, tool: str, category: str, filters: dict[str, Any]) -> dict[str, Any]:
    return run_tool(tool, {"category": category, "filters": filters}, ctx)


def _ids(ctx: ToolContext, category: str, filters: dict[str, Any]) -> set[int]:
    result = _run(ctx, "get_products", category, filters)
    assert result["status"] == "found", result
    assert result["count"] == len(result["ids"])
    return set(result["ids"])


def _expected(engine: Engine, category: str, key: str, values: set[float]) -> set[int]:
    mapping = db_ids(engine)
    return {mapping[sid] for sid in oracle(category, lambda v: v[key] in values)}


def _csv_values(category: str, key: str) -> set[float]:
    return {row[key] for row in oracle_values(category) if row[key] is not None}


@pytest.mark.parametrize(("decimal", "binary"), PAIRS)
def test_capacity_eq_matches_both_sizes(ctx: ToolContext, engine: Engine, decimal: float, binary: float) -> None:
    expected = _expected(engine, "storage", "capacity", {decimal, binary})
    assert expected, "pair has no rows in the price list"
    assert _ids(ctx, "storage", {"capacity": {"$eq": decimal}}) == expected
    assert _ids(ctx, "storage", {"capacity": {"$eq": binary}}) == expected


def test_capacity_pairs_present_in_data_are_really_widened(engine: Engine) -> None:
    """Guard: 250/256 and 500/512 both exist in the CSV, so the widening is observable, not vacuous."""
    values = _csv_values("storage", "capacity")
    assert {250.0, 256.0, 500.0, 512.0} <= values


@pytest.mark.parametrize(
    ("sent", "matched"),
    [
        ([1024, 2048], {1000, 1024, 2000, 2048}),
        ([250, 960], {250, 256, 960}),
        ([512, 500], {500, 512}),
        ([240], {240}),
    ],
)
def test_capacity_in_widened(
    ctx: ToolContext, engine: Engine, sent: list[float], matched: set[float]
) -> None:
    assert _ids(ctx, "storage", {"capacity": {"$in": sent}}) == _expected(engine, "storage", "capacity", matched)


def test_capacity_unlisted_values_not_widened(ctx: ToolContext, engine: Engine) -> None:
    """Every capacity outside the pair table (240, 128, 480, 960, 1920 …) matches only itself."""
    unlisted = sorted(_csv_values("storage", "capacity") - set(PARTNER))
    assert 240.0 in unlisted
    for value in unlisted:
        got = _ids(ctx, "storage", {"capacity": {"$eq": value}})
        assert got == _expected(engine, "storage", "capacity", {value}), value


def test_ram_capacity_not_widened(ctx: ToolContext, engine: Engine) -> None:
    for value in sorted(_csv_values("ram", "capacity")):
        assert _ids(ctx, "ram", {"capacity": {"$eq": value}}) == _expected(engine, "ram", "capacity", {value}), value
    for value in (256, 512, 1024):
        assert _widen("ram", "capacity", "$eq", value) == ("$eq", value)
        assert _widen("ram", "capacity", "$in", [value]) == ("$in", [value])


def test_price_not_widened() -> None:
    assert _widen("storage", "price", "$eq", 1000) == ("$eq", 1000)
    assert _widen("storage", "price", "$in", [512]) == ("$in", [512])
    assert _widen("storage", "capacity", "$gte", 1000) == ("$gte", 1000)
    assert _widen("storage", "capacity", "$lte", 512) == ("$lte", 512)


@pytest.mark.parametrize(
    ("filters", "matched"),
    [
        ({"capacity": {"$eq": 1024}}, {1000, 1024}),
        ({"capacity": {"$eq": 256}}, {250, 256}),
        ({"capacity": {"$in": [512, 240]}}, {500, 512, 240}),
    ],
)
def test_capacity_applied_kept_as_sent(
    ctx: ToolContext, engine: Engine, filters: dict[str, Any], matched: set[float]
) -> None:
    result = _run(ctx, "search_with_filters", "storage", filters)
    assert result["status"] == "found"
    assert result["applied"] == filters
    assert result["count"] == len(_expected(engine, "storage", "capacity", matched))


def test_validator_accepts_binary_form_only_for_pairs(ctx: ToolContext) -> None:
    """1024 is absent from the price list but accepted via 1000; 1023 / RAM 1024 stay unknown."""
    assert 1024.0 not in _csv_values("storage", "capacity")
    assert _run(ctx, "search_with_filters", "storage", {"capacity": {"$eq": 1024}})["status"] == "found"
    for category, value in (("storage", 1023), ("ram", 1024), ("ram", 256)):
        result = _run(ctx, "search_with_filters", category, {"capacity": {"$eq": value}})
        assert result["status"] == "invalid", (category, value)
        assert [e["reason"] for e in result["errors"]] == ["unknown_value"], (category, value)


def test_equivalents_table_exact() -> None:
    assert set(CAPACITY_PAIRS) == set(PAIRS)
    assert set(EQUIVALENT_PAIRS) == {("storage", "capacity")}
    for left, right in PAIRS:
        assert equivalent_numbers("storage", "capacity", left) == [left, right]
        assert equivalent_numbers("storage", "capacity", right) == [right, left]
    for value in (240, 128, 960, 1920, 3000):
        assert equivalent_numbers("storage", "capacity", value) == [float(value)]
    assert equivalent_numbers("ram", "capacity", 1024) == [1024.0]
    assert equivalent_numbers("storage", "price", 1000) == [1000.0]
