"""Поиск «как покупатель в магазине»: фильтры → `find_products`, сверка с CSV-оракулом."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from catalog_testlib import oracle
from sqlalchemy.orm import Session

from catalog.query import count_products, find_products
from catalog.taxonomy import Taxonomy, validate_filters

Values = dict[str, Any]


@dataclass(frozen=True)
class Scenario:
    id: str
    slug: str
    filters: dict[str, Any]
    expect: Callable[[Values], bool]
    anchors: tuple[str, ...] = ()
    empty: bool = False


def _ge(value: Any, bound: float) -> bool:
    return value is not None and value >= bound


SCENARIOS = [
    Scenario(
        "cpu-1-am5-8-cores", "cpu", {"socket": {"$eq": "AM5"}, "cores": {"$gte": 8}},
        lambda v: v["socket"] == "AM5" and _ge(v["cores"], 8),
    ),
    Scenario(
        "cpu-2-intel-no-igpu", "cpu", {"brand": {"$eq": "intel"}, "integrated_graphics": {"$eq": False}},
        lambda v: v["brand"] == "Intel" and v["integrated_graphics"] is False,
    ),
    Scenario(
        "cpu-anchor-lga1151", "cpu", {"socket": {"$eq": "LGA1151"}},
        lambda v: v["socket"] == "LGA1151", anchors=("068336",),
    ),
    Scenario(
        "gpu-1-rtx5060ti-msi", "gpu", {"gpu_model": {"$eq": "RTX 5060 Ti"}, "brand": {"$eq": "MSI"}},
        lambda v: v["gpu_model"] == "RTX 5060 Ti" and v["brand"] == "MSI", anchors=("117290",),
    ),
    Scenario(
        "gpu-2-amd-16gb", "gpu", {"gpu_vendor": {"$eq": "AMD"}, "vram": {"$gte": 16}},
        lambda v: v["gpu_vendor"] == "AMD" and _ge(v["vram"], 16),
    ),
    Scenario(
        "mb-1-lga1700-matx-ddr5", "motherboard",
        {"socket": {"$eq": "LGA1700"}, "form_factor": {"$eq": "mATX"}, "memory_type": {"$eq": "DDR5"}},
        lambda v: v["socket"] == "LGA1700" and v["form_factor"] == "mATX" and v["memory_type"] == "DDR5",
        anchors=("112313",),
    ),
    Scenario(
        "mb-2-amd-b650-b850-4slots", "motherboard",
        {"platform": {"$eq": "AMD"}, "chipset": {"$in": ["B650", "B850"]}, "memory_slots": {"$eq": 4}},
        lambda v: v["platform"] == "AMD" and v["chipset"] in {"B650", "B850"} and v["memory_slots"] == 4,
    ),
    Scenario(
        "ram-1-ddr5-dimm-32plus", "ram",
        {"memory_type": {"$eq": "DDR5"}, "form_factor": {"$eq": "DIMM"}, "capacity": {"$gte": 32}},
        lambda v: v["memory_type"] == "DDR5" and v["form_factor"] == "DIMM" and _ge(v["capacity"], 32),
    ),
    Scenario(
        "ram-2-ddr4-3200-kit2", "ram",
        {"memory_type": {"$eq": "DDR4"}, "frequency": {"$eq": 3200}, "modules": {"$eq": 2}},
        lambda v: v["memory_type"] == "DDR4" and v["frequency"] == 3200 and v["modules"] == 2,
    ),
    Scenario(
        "ram-anchor-kingston-ddr5-32-5200", "ram",
        {"brand": {"$eq": "Kingston"}, "memory_type": {"$eq": "DDR5"}, "capacity": {"$eq": 32},
         "frequency": {"$eq": 5200}},
        lambda v: v["brand"] == "Kingston" and v["memory_type"] == "DDR5" and v["capacity"] == 32
        and v["frequency"] == 5200,
        anchors=("104924",),
    ),
    Scenario(
        "sto-1-ssd-pcie4-1-2tb", "storage",
        {"storage_type": {"$eq": "SSD"}, "interface": {"$eq": "PCIe 4.0"}, "capacity": {"$gte": 1000, "$lte": 2000}},
        lambda v: v["storage_type"] == "SSD" and v["interface"] == "PCIe 4.0"
        and v["capacity"] is not None and 1000 <= v["capacity"] <= 2000,
        anchors=("104260",),
    ),
    Scenario(
        "sto-2-hdd-2.5", "storage", {"storage_type": {"$eq": "HDD"}, "form_factor": {"$eq": '2.5"'}},
        lambda v: v["storage_type"] == "HDD" and v["form_factor"] == '2.5"', anchors=("092415",),
    ),
    Scenario(
        "sto-3-rpm-applies-to-hdd", "storage", {"rpm": {"$eq": 7200}},
        lambda v: v["rpm"] == 7200,
    ),
    Scenario(
        "empty-gt210-16gb", "gpu", {"gpu_model": {"$eq": "GT 210"}, "vram": {"$gte": 16}},
        lambda v: v["gpu_model"] == "GT 210" and _ge(v["vram"], 16), empty=True,
    ),
]


def _validated(tax: Taxonomy, sc: Scenario) -> dict[str, dict[str, Any]]:
    check = validate_filters(tax, sc.slug, sc.filters)
    assert check.ok and check.filters is not None, check.errors
    return check.filters


@pytest.mark.parametrize("sc", SCENARIOS, ids=[s.id for s in SCENARIOS])
def test_search_matches_oracle(tax: Taxonomy, session: Session, sc: Scenario) -> None:
    """[SRCH-*] результат = оракул по CSV; якорные позиции найдены; сортировка цена → source_id."""
    expected = oracle(sc.slug, sc.expect)
    assert (not expected) == sc.empty, f"oracle size {len(expected)}"
    products = find_products(session, sc.slug, _validated(tax, sc))
    assert {p.source_id for p in products} == expected
    assert set(sc.anchors) <= expected
    keys = [(p.price, p.source_id) for p in products]
    assert keys == sorted(keys)


@pytest.mark.parametrize("sc", SCENARIOS, ids=[s.id for s in SCENARIOS])
def test_count_and_limit(tax: Taxonomy, session: Session, sc: Scenario) -> None:
    """[SRCH-count] count = len(find); limit=3 — три самых дешёвых."""
    filters = _validated(tax, sc)
    products = find_products(session, sc.slug, filters)
    assert count_products(session, sc.slug, filters) == len(products)
    assert find_products(session, sc.slug, filters, limit=3) == products[:3]


def test_rpm_only_on_hdd(session: Session, tax: Taxonomy) -> None:
    """[SRCH-sto-3] `rpm` есть только у HDD (applies_when)."""
    check = validate_filters(tax, "storage", {"rpm": {"$gte": 0}})
    assert check.ok and check.filters is not None
    with_rpm = {p.source_id for p in find_products(session, "storage", check.filters)}
    assert with_rpm == oracle("storage", lambda v: v["storage_type"] == "HDD" and v["rpm"] is not None)
    assert with_rpm
