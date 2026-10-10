"""Валидатор S1: фильтр `price`, `ops` из таксономии, подсказки `suggest` (rapidfuzz).

Маленькая таксономия с реальными названиями видеочипов из `gpu.csv` и `key_alt` из `config/categories/gpu.yaml`.
"""

from __future__ import annotations

from typing import Any

import pytest

from catalog.taxonomy import Taxonomy, validate_filters

SCALAR_OPS = ["$eq", "$in"]
NUM_OPS = ["$eq", "$in", "$gte", "$lte"]
PRICE_OPS = ["$gte", "$lte"]
GPU_MODELS = [
    ("RTX 5060", 15), ("RTX 5060 Ti", 12), ("RTX 5070", 11), ("RTX 5080", 9), ("GT 1030", 5),
    ("RTX 5070 Ti", 5), ("GT 210", 4), ("RX 9070", 1),
]

TAX = Taxonomy.model_validate(
    {
        "version": 1,
        "source": "1sm_price.xlsx",
        "price_list_date": "2026-10-06",
        "categories": [
            {
                "slug": "gpu",
                "label": "Видеокарты",
                "slug_alt": [],
                "product_count": 62,
                "attributes": [
                    {
                        "key": "gpu_model", "label": "Видеочип",
                        "key_alt": ["видеочип", "графический процессор", "чип", "модель видеокарты"],
                        "type": "enum", "unit": None, "applies_when": None, "ops": SCALAR_OPS,
                        "values": [{"value": v, "count": c} for v, c in GPU_MODELS],
                    },
                    {
                        "key": "vram", "label": "Объём памяти", "key_alt": ["видеопамять", "объём памяти", "память"],
                        "type": "num", "unit": "GB", "applies_when": None, "ops": NUM_OPS,
                        "range": {"min": 2, "max": 16},
                        "values": [{"value": 2, "count": 9}, {"value": 8, "count": 30}, {"value": 16, "count": 23}],
                    },
                    {
                        "key": "bus", "label": "Шина", "key_alt": [], "type": "num", "unit": "bit",
                        "applies_when": None, "ops": ["$eq"], "range": {"min": 64, "max": 128},
                        "values": [{"value": 64, "count": 9}, {"value": 128, "count": 53}],
                    },
                    {
                        "key": "price", "label": "Цена", "key_alt": ["цена", "стоимость", "бюджет"],
                        "type": "num", "unit": "RUB", "applies_when": None, "ops": PRICE_OPS,
                        "range": {"min": 2990, "max": 884799}, "values": [],
                    },
                ],
                "card_attributes": [],
            }
        ],
    }
)


def _errors(filters: Any) -> list[tuple[str, str, list[Any], list[Any]]]:
    result = validate_filters(TAX, "gpu", filters)
    assert not result.ok and result.filters is None
    return [(e.field, e.reason, e.allowed, e.suggest) for e in result.errors]


def test_price_bounds_ok() -> None:
    """[VS-1] price `$lte` и `$gte`+`$lte` → ok, числа float."""
    result = validate_filters(TAX, "gpu", {"price": {"$lte": 13000}})
    assert result.ok and result.filters == {"price": {"$lte": 13000.0}}
    assert isinstance(result.filters["price"]["$lte"], float)
    result = validate_filters(TAX, "gpu", {"price": {"$gte": 5000, "$lte": 20000}})
    assert result.ok and result.filters == {"price": {"$gte": 5000.0, "$lte": 20000.0}}
    assert all(isinstance(v, float) for v in result.filters["price"].values())
    assert validate_filters(TAX, "gpu", {"price": {"$gte": 0}}).ok


@pytest.mark.parametrize(
    ("ops", "reason", "allowed"),
    [
        ({"$eq": 5000}, "bad_op", PRICE_OPS),
        ({"$in": [5000]}, "bad_op", PRICE_OPS),
        ({"$lte": -1}, "bad_type", ["number >= 0"]),
        ({"$lte": "дёшево"}, "bad_type", None),
        ({"$gte": True}, "bad_type", None),
    ],
)
def test_price_rejected(ops: dict[str, Any], reason: str, allowed: list[str] | None) -> None:
    """[VS-1] price: `$eq`/`$in` → bad_op (allowed `$gte`/`$lte`), отрицательное/текст → bad_type."""
    errors = _errors({"price": ops})
    assert [(f, r) for f, r, _, _ in errors] == [("price", reason)]
    if allowed is not None:
        assert errors[0][2] == allowed
    assert errors[0][3] == []


def test_price_nan_rejected() -> None:
    """[VS-1] NaN — не «число ≥ 0»: валидатор не должен его пропускать."""
    errors = _errors({"price": {"$lte": float("nan")}})
    assert [(f, r) for f, r, _, _ in errors] == [("price", "bad_type")]


@pytest.mark.parametrize(
    "filters",
    [
        {"vram": {"$gte": float("nan")}},
        {"vram": {"$lte": float("inf")}},
        {"vram": {"$eq": float("-inf")}},
        {"bus": {"$eq": float("nan")}},
        {"price": {"$gte": float("-inf")}},
        {"price": {"$lte": float("inf")}},
        {"vram": {"$gte": 10**400}},
    ],
)
def test_non_finite_bad_type(filters: dict[str, Any]) -> None:
    """[VS-4] NaN / ±inf / целое вне float на любом `num` → bad_type без подсказок."""
    errors = _errors(filters)
    key = next(iter(filters))
    assert [(f, r, s) for f, r, _, s in errors] == [(key, "bad_type", [])]
    if key == "price":
        assert errors[0][2] == ["number >= 0"]


def test_ops_come_from_taxonomy() -> None:
    """[VAL-3 / S1] допустимые операции берутся из `ops` атрибута, а не из типа."""
    errors = _errors({"bus": {"$gte": 64}})
    assert [(f, r, a) for f, r, a, _ in errors] == [("bus", "bad_op", ["$eq"])]
    assert validate_filters(TAX, "gpu", {"bus": {"$eq": 128}}).ok


def test_suggest_unknown_value() -> None:
    """[VS-2] "5070" → подсказки содержат "RTX 5070", не больше трёх."""
    errors = _errors({"gpu_model": {"$eq": "5070"}})
    assert [(f, r) for f, r, _, _ in errors] == [("gpu_model", "unknown_value")]
    allowed, suggest = errors[0][2], errors[0][3]
    assert allowed == [v for v, _ in GPU_MODELS]
    assert "RTX 5070" in suggest
    assert 1 <= len(suggest) <= 3
    assert set(suggest) <= set(allowed)


def test_suggest_num_value_typed() -> None:
    """[VS-2] для `num` подсказки — исходные типизированные значения из `allowed`."""
    errors = _errors({"vram": {"$eq": 6}})
    assert errors[0][1] == "unknown_value"
    assert all(isinstance(v, int) for v in errors[0][3])
    assert set(errors[0][3]) <= {2, 8, 16}


def test_both_5070_reachable_via_in() -> None:
    """[VS-2] "RTX 5070" и "RTX 5070 Ti" вместе через `$in`."""
    result = validate_filters(TAX, "gpu", {"gpu_model": {"$in": ["rtx 5070", "RTX 5070 TI"]}})
    assert result.ok and result.filters == {"gpu_model": {"$in": ["RTX 5070", "RTX 5070 Ti"]}}


def test_suggest_unknown_key() -> None:
    """[VS-3] "память" → `vram` через `key_alt`; "zzz" → пусто."""
    errors = _errors({"память": {"$eq": 8}})
    assert [(f, r) for f, r, _, _ in errors] == [("память", "unknown_key")]
    assert errors[0][2] == ["gpu_model", "vram", "bus", "price"]
    assert "vram" in errors[0][3] and len(errors[0][3]) <= 3
    errors = _errors({"zzz": {"$eq": 8}})
    assert errors[0][1] == "unknown_key" and errors[0][3] == []
    errors = _errors({"бюджет": {"$lte": 1}})
    assert errors[0][3][0] == "price"


@pytest.mark.parametrize(
    "filters",
    [
        {"gpu_model": {"$gte": "RTX"}},
        {"vram": {"$eq": "8"}},
        {"gpu_model": {"$in": "GT 210"}},
        {"gpu_model": {"$in": []}},
        {"gpu_model": {}},
        {"price": "13000"},
    ],
)
def test_other_reasons_no_suggest(filters: dict[str, Any]) -> None:
    """[VS-4] причины кроме unknown_value/unknown_key → `suggest == []`."""
    errors = _errors(filters)
    assert errors and all(r in ("bad_op", "bad_type") and s == [] for _, r, _, s in errors)


@pytest.mark.parametrize(
    ("category", "filters"),
    [
        ("gpu", None),
        ("gpu", ["vram"]),
        ("gpu", {"vram": None}),
        ("gpu", {"vram": {"$eq": {"a": 1}}}),
        ("gpu", {1: {"$eq": 1}}),
        (None, {}),
        (["gpu"], {}),
        ("gpu", {"price": None}),
        ("gpu", {"price": {"$gte": [1]}}),
        ("gpu", {"price": {"$gte": {"x": 1}}}),
        ("gpu", {"price": {"$lte": None}}),
        ("gpu", {"gpu_model": {"$eq": 10**400}}),
    ],
)
def test_never_raises_with_price(category: Any, filters: Any) -> None:
    """[VS-4] VAL-7 + price: никаких исключений, только ошибки-данные."""
    result = validate_filters(TAX, category, filters)
    assert not result.ok and result.errors


@pytest.mark.parametrize(
    "filters",
    [
        {"price": {"$gte": 10**400}},
        {"vram": {"$gte": 10**400}},
        {"vram": {"$eq": 10**400}},
    ],
)
def test_never_raises_on_huge_int(filters: Any) -> None:
    """[VS-4] целое, не влезающее в float (валидный JSON), — данные, а не исключение (контракт: never raises)."""
    validate_filters(TAX, "gpu", filters)
