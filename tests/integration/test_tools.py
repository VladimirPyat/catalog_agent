"""Четыре инструмента каталога через `run_tool` на реальной БД; ожидания — независимый CSV-оракул."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from catalog_testlib import SLUGS, db_ids, oracle_values
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from catalog.filters import get_all_filters
from catalog.tools import ToolContext, run_tool
from db.orm import Product

Row = dict[str, Any]
AVAILABILITY_RANK = {"in_stock": 0, "on_order": 1, "out_of_stock": 2}


@dataclass(frozen=True)
class Scenario:
    id: str
    slug: str
    filters: dict[str, Any]
    expect: Callable[[Row], bool]
    count: int | None = None


def _ge(value: Any, bound: float) -> bool:
    return value is not None and value >= bound


SCENARIOS = [
    Scenario(
        "cpu-am5-8cores", "cpu", {"socket": {"$eq": "AM5"}, "cores": {"$gte": 8}},
        lambda v: v["socket"] == "AM5" and _ge(v["cores"], 8),
    ),
    Scenario(
        "gpu-rtx5070-in", "gpu", {"gpu_model": {"$in": ["RTX 5070", "RTX 5070 Ti"]}},
        lambda v: v["gpu_model"] in ("RTX 5070", "RTX 5070 Ti"), count=16,
    ),
    Scenario(
        "gpu-amd-16gb", "gpu", {"gpu_vendor": {"$eq": "AMD"}, "vram": {"$gte": 16}},
        lambda v: v["gpu_vendor"] == "AMD" and _ge(v["vram"], 16),
    ),
    Scenario(
        "mb-am4-ddr4-13000-overclockers-2", "motherboard",
        {"socket": {"$eq": "AM4"}, "memory_type": {"$eq": "DDR4"}, "price": {"$lte": 13000}},
        lambda v: v["socket"] == "AM4" and v["memory_type"] == "DDR4" and v["price"] <= 13000,
    ),
    Scenario(
        "ram-ddr4-3200-16-vk-2", "ram",
        {"memory_type": {"$eq": "DDR4"}, "frequency": {"$eq": 3200}, "capacity": {"$eq": 16}},
        lambda v: v["memory_type"] == "DDR4" and v["frequency"] == 3200 and v["capacity"] == 16,
    ),
    Scenario(
        "sto-ssd-m2-1000", "storage",
        {"storage_type": {"$eq": "SSD"}, "form_factor": {"$eq": "M.2"}, "capacity": {"$eq": 1000}},
        lambda v: v["storage_type"] == "SSD" and v["form_factor"] == "M.2" and v["capacity"] == 1000,
    ),
    Scenario("gpu-gt1030-dns-4", "gpu", {"gpu_model": {"$eq": "GT 1030"}}, lambda v: v["gpu_model"] == "GT 1030"),
    Scenario(
        "sto-price-5000-10000", "storage", {"price": {"$gte": 5000, "$lte": 10000}},
        lambda v: 5000 <= v["price"] <= 10000,
    ),
    *[Scenario(f"{slug}-all", slug, {}, lambda v: True) for slug in SLUGS],
]
EMPTY = {"gpu_model": {"$eq": "GT 210"}, "vram": {"$gte": 16}}


def _call(ctx: ToolContext, name: str, args: Any) -> dict[str, Any]:
    result = run_tool(name, args, ctx)
    json.dumps(result, ensure_ascii=False)
    return result


def _oracle_rows(slug: str, predicate: Callable[[Row], bool]) -> list[Row]:
    return [r for r in oracle_values(slug) if predicate(r)]


@pytest.fixture(scope="module")
def ids_map(engine: Engine) -> dict[str, int]:
    return db_ids(engine)


def test_filters_by_category(ctx: ToolContext, session: Session) -> None:
    """[TL-filters] gpu → ok + атрибуты `get_all_filters` (с `price`); неизвестная категория → invalid + slugs."""
    result = _call(ctx, "filters_by_category", {"category": "gpu"})
    gpu = next(c for c in get_all_filters(session)["categories"] if c["slug"] == "gpu")
    assert result["status"] == "ok" and result["errors"] == []
    assert (result["category"], result["label"], result["product_count"]) == ("gpu", gpu["label"], 105)
    assert result["filters"] == gpu["attributes"]
    assert result["filters"][-1]["key"] == "price"

    result = _call(ctx, "filters_by_category", {"category": "psu"})
    assert result["status"] == "invalid"
    assert [(e["field"], e["reason"], e["allowed"]) for e in result["errors"]] == [
        ("category", "unknown_category", list(SLUGS))
    ]


@pytest.mark.parametrize("sc", SCENARIOS, ids=[s.id for s in SCENARIOS])
def test_search_and_ids_match_oracle(ctx: ToolContext, ids_map: dict[str, int], sc: Scenario) -> None:
    """[TL-ops] `count` == |оракул|, множество `ids` == оракул; [TL-status] found."""
    rows = _oracle_rows(sc.slug, sc.expect)
    assert rows, f"{sc.id}: empty oracle"
    if sc.count is not None:
        assert len(rows) == sc.count
    expected = {ids_map[r["source_id"]] for r in rows}

    search = _call(ctx, "search_with_filters", {"category": sc.slug, "filters": sc.filters})
    assert search["status"] == "found", search["errors"]
    assert search["count"] == len(rows)
    assert list(search) == ["status", "category", "applied", "count", "errors"]

    products = _call(ctx, "get_products", {"category": sc.slug, "filters": sc.filters})
    assert products["status"] == "found"
    assert products["count"] == len(rows)
    assert len(products["ids"]) == len(set(products["ids"]))
    assert set(products["ids"]) == expected
    assert products["truncated"] is False
    assert list(products) == ["status", "category", "applied", "count", "ids", "truncated", "errors"]


def test_status_empty(ctx: ToolContext) -> None:
    """[TL-status] empty / not_found на GT 210 + vram ≥ 16."""
    assert not _oracle_rows("gpu", lambda v: v["gpu_model"] == "GT 210" and _ge(v["vram"], 16))
    search = _call(ctx, "search_with_filters", {"category": "gpu", "filters": EMPTY})
    assert (search["status"], search["count"], search["errors"]) == ("empty", 0, [])
    products = _call(ctx, "get_products", {"category": "gpu", "filters": EMPTY})
    assert (products["status"], products["ids"], products["count"], products["truncated"]) == (
        "not_found", [], 0, False
    )
    options = _call(ctx, "get_options", {"category": "gpu", "filters": EMPTY})
    assert (options["status"], options["count"]) == ("empty", 0)


@pytest.mark.parametrize(
    ("filters", "field", "reason", "suggest_has"),
    [
        ({"память": {"$eq": 8}}, "память", "unknown_key", "vram"),
        ({"gpu_model": {"$eq": "5070"}}, "gpu_model", "unknown_value", "RTX 5070"),
        ({"gpu_model": {"$gte": "RTX 5070"}}, "gpu_model", "bad_op", None),
        ({"price": {"$eq": 5000}}, "price", "bad_op", None),
    ],
)
@pytest.mark.parametrize("tool", ["search_with_filters", "get_options", "get_products"])
def test_status_invalid(
    ctx: ToolContext, tool: str, filters: dict[str, Any], field: str, reason: str, suggest_has: str | None
) -> None:
    """[TL-status] invalid: ошибки с `allowed` + `suggest`; запроса нет → `count: null` (amendment 1)."""
    result = _call(ctx, tool, {"category": "gpu", "filters": filters})
    assert result["status"] == "invalid"
    assert [(e["field"], e["reason"]) for e in result["errors"]] == [(field, reason)]
    err = result["errors"][0]
    assert err["allowed"] and isinstance(err["suggest"], list)
    if suggest_has is not None:
        assert suggest_has in err["suggest"] and len(err["suggest"]) <= 3
    else:
        assert err["suggest"] == []
    assert "count" in result and result["count"] is None
    assert result["applied"] == {}
    if tool == "get_products":
        assert result["ids"] == [] and result["truncated"] is None


def test_unknown_value_suggest_both_5070(ctx: ToolContext) -> None:
    """[TL-status] "5070" на реальной таксономии → и "RTX 5070", и "RTX 5070 Ti" среди подсказок."""
    result = _call(ctx, "search_with_filters", {"category": "gpu", "filters": {"gpu_model": {"$eq": "5070"}}})
    assert {"RTX 5070", "RTX 5070 Ti"} <= set(result["errors"][0]["suggest"])


def test_applied_normalised(ctx: ToolContext) -> None:
    """[TL-applied] каноническое написание, числа float."""
    filters = {"gpu_model": {"$eq": "rtx 5070"}, "vram": {"$gte": 12}, "price": {"$lte": 200000}}
    for tool in ("search_with_filters", "get_options", "get_products"):
        result = _call(ctx, tool, {"category": "gpu", "filters": filters})
        assert result["applied"] == {
            "gpu_model": {"$eq": "RTX 5070"}, "vram": {"$gte": 12.0}, "price": {"$lte": 200000.0}
        }, tool
        assert isinstance(result["applied"]["vram"]["$gte"], float)
        assert isinstance(result["applied"]["price"]["$lte"], float)


def _counts(rows: list[Row], key: str) -> list[dict[str, Any]]:
    counter = Counter(r[key] for r in rows if r[key] is not None)
    return [{"value": v, "count": c} for v, c in sorted(counter.items(), key=lambda vc: (-vc[1], vc[0]))][:20]


def _num_counts(rows: list[Row], key: str) -> list[dict[str, Any]]:
    counter = Counter(r[key] for r in rows if r[key] is not None)
    return [{"value": v, "count": c} for v, c in sorted(counter.items())]


def _opt(result: dict[str, Any], key: str) -> dict[str, Any]:
    return next(o for o in result["options"] if o["key"] == key)


def test_options_default_keys(ctx: ToolContext) -> None:
    """[TL-options] RTX 5070: без `gpu_model`/`price`; `brand` = оракул; ключи с < 2 значений опущены."""
    rows = _oracle_rows("gpu", lambda v: v["gpu_model"] == "RTX 5070")
    result = _call(ctx, "get_options", {"category": "gpu", "filters": {"gpu_model": {"$eq": "RTX 5070"}}})
    assert result["status"] == "ok" and result["count"] == len(rows)
    keys = [o["key"] for o in result["options"]]
    assert "gpu_model" not in keys and "price" not in keys
    expected_keys = [
        k for k in ("brand", "gpu_vendor", "vram", "memory_type") if len({r[k] for r in rows if r[k] is not None}) >= 2
    ]
    assert keys == expected_keys
    assert "gpu_vendor" not in keys
    brand = _opt(result, "brand")
    assert brand["values"] == _counts(rows, "brand")
    assert (brand["type"], brand["range"]) == ("enum", None)
    assert list(brand) == ["key", "label", "type", "unit", "values", "range"]
    assert list(result) == ["status", "category", "applied", "count", "options", "errors"]


def test_options_price_range(ctx: ToolContext) -> None:
    """[TL-options] `keys: [price]` → range = min/max оракула, `values == []`."""
    rows = _oracle_rows("gpu", lambda v: v["gpu_model"] == "RTX 5070")
    result = _call(
        ctx, "get_options", {"category": "gpu", "filters": {"gpu_model": {"$eq": "RTX 5070"}}, "keys": ["price"]}
    )
    price = _opt(result, "price")
    prices = [r["price"] for r in rows]
    assert [o["key"] for o in result["options"]] == ["price"]
    assert price["values"] == []
    assert price["range"] == {"min": min(prices), "max": max(prices)}


def test_options_facet_own_filter_removed(ctx: ToolContext) -> None:
    """[TL-options] `keys: [gpu_model]` при фильтре по `gpu_model` → счётчики по остальным фильтрам."""
    filters = {"gpu_model": {"$eq": "RTX 5070"}, "brand": {"$eq": "Palit"}}
    rows = _oracle_rows("gpu", lambda v: v["brand"] == "Palit")
    result = _call(ctx, "get_options", {"category": "gpu", "filters": filters, "keys": ["gpu_model"]})
    assert result["status"] == "ok"
    assert result["count"] == len([r for r in rows if r["gpu_model"] == "RTX 5070"])
    model = _opt(result, "gpu_model")
    assert model["values"] == _counts(rows, "gpu_model")
    assert len({r["gpu_model"] for r in rows}) >= 2


def test_options_num_key(ctx: ToolContext) -> None:
    """[TL-options] `num`: все значения по возрастанию + range; ≤ 20 не применяется."""
    rows = _oracle_rows("ram", lambda v: v["memory_type"] == "DDR4")
    result = _call(ctx, "get_options", {"category": "ram", "filters": {"memory_type": {"$eq": "DDR4"}},
                                        "keys": ["frequency", "capacity"]})
    for key in ("frequency", "capacity"):
        opt = _opt(result, key)
        expected = _num_counts(rows, key)
        assert opt["values"] == expected
        assert opt["range"] == {"min": expected[0]["value"], "max": expected[-1]["value"]}
        assert all(isinstance(v["value"], int) for v in opt["values"] if float(v["value"]).is_integer())


def test_options_enum_capped_at_20(ctx: ToolContext) -> None:
    """[TL-options] enum/str ≤ 20 значений, по убыванию числа, затем по значению (cpu `model` = много значений)."""
    rows = _oracle_rows("cpu", lambda v: True)
    assert len({r["model"] for r in rows}) > 20
    result = _call(ctx, "get_options", {"category": "cpu", "keys": ["model"]})
    assert _opt(result, "model")["values"] == _counts(rows, "model")


def test_options_unknown_key(ctx: ToolContext) -> None:
    """[TL-options] неизвестный ключ в `keys` → invalid (unknown_key, suggest)."""
    result = _call(ctx, "get_options", {"category": "gpu", "keys": ["brand", "память"]})
    assert result["status"] == "invalid"
    assert [(e["field"], e["reason"]) for e in result["errors"]] == [("память", "unknown_key")]
    assert "vram" in result["errors"][0]["suggest"]


def _ordered(rows: list[Row], ids_map: dict[str, int]) -> list[int]:
    keyed = sorted(
        (AVAILABILITY_RANK[r["availability"]], r["price"], ids_map[r["source_id"]]) for r in rows
    )
    return [pid for _, _, pid in keyed]


@pytest.mark.parametrize(
    ("slug", "filters", "predicate"),
    [
        ("motherboard", {"socket": {"$eq": "AM5"}}, lambda v: v["socket"] == "AM5"),
        (
            "gpu", {"gpu_model": {"$in": ["RTX 5070", "RTX 5070 Ti"]}},
            lambda v: v["gpu_model"] in ("RTX 5070", "RTX 5070 Ti"),
        ),
    ],
    ids=["mb-am5", "gpu-5070-ties"],
)
def test_products_order_and_limit(
    ctx: ToolContext, ids_map: dict[str, int], slug: str, filters: dict[str, Any], predicate: Callable[[Row], bool]
) -> None:
    """[TL-order] наличие → цена → id; `limit: 3` → первые 3, truncated, count не меняется."""
    rows = _oracle_rows(slug, predicate)
    if slug == "motherboard":
        assert {r["availability"] for r in rows} == set(AVAILABILITY_RANK)
    expected = _ordered(rows, ids_map)
    result = _call(ctx, "get_products", {"category": slug, "filters": filters})
    assert result["ids"] == expected
    limited = _call(ctx, "get_products", {"category": slug, "filters": filters, "limit": 3})
    assert limited["ids"] == expected[:3]
    assert (limited["truncated"], limited["count"], limited["status"]) == (True, len(rows), "found")
    exact = _call(ctx, "get_products", {"category": slug, "filters": filters, "limit": len(rows)})
    assert (exact["ids"], exact["truncated"]) == (expected, False)


def test_ids_exist_not_deleted(ctx: ToolContext, session: Session) -> None:
    """[TL-ids] все id есть в `products` и не удалены; результат сериализуется в JSON."""
    alive = set(session.scalars(select(Product.id).where(Product.is_deleted.is_(False))))
    for sc in SCENARIOS:
        result = _call(ctx, "get_products", {"category": sc.slug, "filters": sc.filters})
        assert set(result["ids"]) <= alive, sc.id
        assert all(type(i) is int for i in result["ids"])
        json.dumps(result)


VALID_SHAPES = {
    "filters_by_category": (
        {"category": "gpu"},
        ["status", "category", "label", "product_count", "filters", "errors"],
    ),
    "search_with_filters": (
        {"category": "gpu", "filters": {"gpu_model": {"$eq": "RTX 5070"}}},
        ["status", "category", "applied", "count", "errors"],
    ),
    "get_options": (
        {"category": "gpu", "filters": {"gpu_model": {"$eq": "RTX 5070"}}},
        ["status", "category", "applied", "count", "options", "errors"],
    ),
    "get_products": (
        {"category": "gpu", "filters": {"gpu_model": {"$eq": "RTX 5070"}}},
        ["status", "category", "applied", "count", "ids", "truncated", "errors"],
    ),
}
NULL_KEYS = {"count", "truncated", "product_count", "label"}
EMPTY_COLLECTIONS: dict[str, Any] = {"applied": {}, "ids": [], "options": [], "filters": []}
FILTER_TOOLS = ["search_with_filters", "get_options", "get_products"]
INVALID_CALLS: list[tuple[str, Any, str | None, str]] = [
    ("filters_by_category", {"category": "psu"}, "psu", "unknown_category"),
    ("filters_by_category", {"category": 5}, None, "bad_arg"),
    ("filters_by_category", "{not json", None, "bad_json"),
    ("filters_by_category", {"category": "gpu", "extra": 1}, "gpu", "bad_arg"),
    *[(t, {"category": "psu", "filters": {}}, "psu", "unknown_category") for t in FILTER_TOOLS],
    *[
        (t, {"category": "gpu", "filters": {"gpu_model": {"$eq": "5070"}}}, "gpu", "unknown_value")
        for t in FILTER_TOOLS
    ],
    *[(t, {"category": "gpu", "filters": {"price": {"$eq": 1}}}, "gpu", "bad_op") for t in FILTER_TOOLS],
    *[(t, '{"category": "gpu", "filters": ', None, "bad_json") for t in FILTER_TOOLS],
    *[(t, {"category": "gpu", "filters": []}, "gpu", "bad_arg") for t in FILTER_TOOLS],
    *[(t, {"category": ["gpu"], "filters": {}}, None, "bad_arg") for t in FILTER_TOOLS],
    ("get_options", {"category": "gpu", "keys": ["память"]}, "gpu", "unknown_key"),
    ("get_products", {"category": "gpu", "limit": 0}, "gpu", "bad_arg"),
]


@pytest.mark.parametrize(
    ("tool", "args", "category", "reason"),
    INVALID_CALLS,
    ids=[f"{t}-{r}-{i}" for i, (t, _, _, r) in enumerate(INVALID_CALLS)],
)
def test_invalid_shape(ctx: ToolContext, tool: str, args: Any, category: str | None, reason: str) -> None:
    """[TL-invalid-shape] те же ключи и порядок, что у валидного ответа; null-скаляры, пустые коллекции, errors."""
    valid_args, keys = VALID_SHAPES[tool]
    valid = _call(ctx, tool, valid_args)
    assert valid["status"] in ("ok", "found") and list(valid) == keys

    result = _call(ctx, tool, args)
    json.dumps(result, allow_nan=False)
    assert result["status"] == "invalid"
    assert list(result) == keys
    assert result["category"] == category
    assert result["errors"] and reason in [e["reason"] for e in result["errors"]]
    for key in keys:
        if key in NULL_KEYS:
            assert result[key] is None, key
        elif key in EMPTY_COLLECTIONS:
            assert result[key] == EMPTY_COLLECTIONS[key], key
            assert type(result[key]) is type(EMPTY_COLLECTIONS[key]), key


@pytest.mark.parametrize("tool", FILTER_TOOLS)
def test_valid_empty_query_count_zero(ctx: ToolContext, tool: str) -> None:
    """[TL-invalid-shape] валидный пустой запрос: `count: 0` (не null), ключи как у валидного ответа."""
    result = _call(ctx, tool, {"category": "gpu", "filters": EMPTY})
    assert result["status"] in ("empty", "not_found")
    assert result["count"] == 0 and type(result["count"]) is int
    assert list(result) == VALID_SHAPES[tool][1]
    if tool == "get_products":
        assert result["truncated"] is False and result["ids"] == []


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("filters_by_category", {"category": "storage"}),
        ("search_with_filters", {"category": "gpu", "filters": {"gpu_model": {"$in": ["RTX 5070", "RTX 5070 Ti"]}}}),
        ("get_options", {"category": "motherboard", "filters": {"socket": {"$eq": "AM5"}}}),
        ("get_products", {"category": "motherboard", "filters": {"socket": {"$eq": "AM5"}}}),
        ("search_with_filters", {"category": "gpu", "filters": {"gpu_model": {"$eq": "5070"}}}),
    ],
)
def test_determinism(ctx: ToolContext, tool: str, args: dict[str, Any]) -> None:
    """[TL-determinism] одинаковый вызов дважды → одинаковый JSON."""
    first = json.dumps(_call(ctx, tool, args), ensure_ascii=False, sort_keys=False)
    second = json.dumps(_call(ctx, tool, args), ensure_ascii=False, sort_keys=False)
    assert first == second


def test_bad_input_never_raises(ctx: ToolContext) -> None:
    """[TL-bad-input] unknown_tool / bad_json / bad_arg; args строкой JSON == dict."""
    result = _call(ctx, "drop_table", {"category": "gpu"})
    assert result["status"] == "invalid"
    assert [(e["field"], e["reason"]) for e in result["errors"]] == [("name", "unknown_tool")]
    assert result["errors"][0]["allowed"] == ["filters_by_category", "search_with_filters", "get_options",
                                              "get_products"]
    assert _call(ctx, None, {})["errors"][0]["reason"] == "unknown_tool"

    for raw in ("{not json", "[1, 2]", "", "null"):
        result = _call(ctx, "search_with_filters", raw)
        assert result["status"] == "invalid", raw
        assert [e["reason"] for e in result["errors"]] == ["bad_json"], raw

    bad_args = [
        ("get_products", {"category": "gpu", "limit": 0}),
        ("get_products", {"category": "gpu", "limit": "5"}),
        ("get_products", {"category": "gpu", "limit": True}),
        ("search_with_filters", {"category": "gpu", "filters": []}),
        ("search_with_filters", {"category": "gpu", "extra": 1}),
        ("search_with_filters", {"filters": {}}),
        ("get_options", {"category": "gpu", "keys": "brand"}),
        ("filters_by_category", {"category": 5}),
        ("search_with_filters", [1, 2]),
    ]
    for name, args in bad_args:
        result = _call(ctx, name, args)
        assert result["status"] == "invalid", (name, args)
        assert result["errors"] and all(e["reason"] == "bad_arg" for e in result["errors"]), (name, args, result)

    args = {"category": "gpu", "filters": {"gpu_model": {"$in": ["RTX 5070", "RTX 5070 Ti"]}}, "limit": 4}
    assert _call(ctx, "get_products", json.dumps(args)) == _call(ctx, "get_products", args)


@pytest.mark.parametrize(
    ("tool", "args", "error"),
    [
        ("search_with_filters", {"category": "gpu", "filters": {"price": {"$lte": 10**400}}}, ("price", "bad_type")),
        ("search_with_filters", {"category": "gpu", "filters": {"vram": {"$gte": 10**400}}}, ("vram", "bad_type")),
        (
            "search_with_filters", '{"category": "gpu", "filters": {"price": {"$lte": 1' + "0" * 5000 + "}}}",
            ("args", "bad_json"),
        ),
        ("get_products", {"category": "gpu", "limit": 10**30}, ("limit", "bad_arg")),
    ],
    ids=["price-huge-int", "num-huge-int", "json-5000-digit-int", "limit-huge"],
)
def test_bad_numbers_never_raise(ctx: ToolContext, tool: str, args: Any, error: tuple[str, str]) -> None:
    """[TL-bad-input] плохие числа от модели → invalid с нужной причиной, без исключения (контракт: never raises)."""
    result = _call(ctx, tool, args)
    assert result["status"] == "invalid"
    assert [(e["field"], e["reason"]) for e in result["errors"]] == [error]


@pytest.mark.parametrize(
    ("raw", "field"),
    [
        ('{"category": "gpu", "filters": {"vram": {"$gte": NaN}}}', "vram"),
        ('{"category": "gpu", "filters": {"vram": {"$lte": Infinity}}}', "vram"),
        ('{"category": "gpu", "filters": {"vram": {"$in": [8, NaN]}}}', "vram"),
        ('{"category": "gpu", "filters": {"price": {"$gte": -Infinity}}}', "price"),
        ('{"category": "gpu", "filters": {"price": {"$lte": 1e400}}}', "price"),
        ('{"category": "ram", "filters": {"frequency": {"$eq": NaN}}}', "frequency"),
    ],
)
@pytest.mark.parametrize("tool", ["search_with_filters", "get_options", "get_products"])
def test_non_finite_numbers_invalid(ctx: ToolContext, tool: str, raw: str, field: str) -> None:
    """[TL-bad-input] NaN / ±Infinity на любом числовом фильтре → invalid bad_type, результат — строгий JSON."""
    result = _call(ctx, tool, raw)
    json.dumps(result, allow_nan=False)
    assert result["status"] == "invalid"
    assert [(e["field"], e["reason"]) for e in result["errors"]] == [(field, "bad_type")]


def test_limit_bounds(ctx: ToolContext) -> None:
    """[TL-bad-input] `limit` = 2^63−1 (максимум SQLite INTEGER) работает; 2^63 → bad_arg; битые байты → bad_json."""
    full = _call(ctx, "get_products", {"category": "gpu"})
    biggest = _call(ctx, "get_products", {"category": "gpu", "limit": 2**63 - 1})
    assert (biggest["ids"], biggest["truncated"]) == (full["ids"], False)
    over = _call(ctx, "get_products", {"category": "gpu", "limit": 2**63})
    assert over["status"] == "invalid" and [e["reason"] for e in over["errors"]] == ["bad_arg"]
    assert _call(ctx, "get_products", b"\xff\xfe")["errors"][0]["reason"] == "bad_json"


def test_price_nan_invalid(ctx: ToolContext) -> None:
    """[TL-bad-input] `NaN` (json.loads его принимает) — не «число ≥ 0» → invalid, результат — строгий JSON."""
    result = _call(ctx, "search_with_filters", '{"category": "gpu", "filters": {"price": {"$lte": NaN}}}')
    json.dumps(result, allow_nan=False)
    assert result["status"] == "invalid"
