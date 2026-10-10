"""`get_all_filters` / `refresh_filters` / `category_list` на реальной БД (контракт `taxonomy` § S1 additions)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from catalog_testlib import EXPECTED_ROWS, PROJECT_ROOT, SLUGS, category_yaml, csv_rows
from sqlalchemy.orm import Session

from catalog.filters import category_list, get_all_filters, refresh_filters
from catalog.taxonomy import Taxonomy

PRICE_ENTRY_KEYS = ["key", "label", "key_alt", "type", "unit", "applies_when", "ops", "range", "values"]
NUM_OPS = ["$eq", "$in", "$gte", "$lte"]
SCALAR_OPS = ["$eq", "$in"]


def test_get_all_filters_equals_snapshot(session: Session, tax_dir: Path) -> None:
    """[FLT-1] runtime-вывод == `taxonomy.json` (включая порядок ключей); `refresh_filters` → `Taxonomy`."""
    data = get_all_filters(session)
    snapshot_text = (tax_dir / "taxonomy.json").read_text(encoding="utf-8")
    assert data == json.loads(snapshot_text)
    assert json.dumps(data, ensure_ascii=False, indent=2) + "\n" == snapshot_text
    tax = refresh_filters(session)
    assert isinstance(tax, Taxonomy)
    assert tax.model_dump(mode="json", exclude_unset=True) == data


def _cat(data: dict, slug: str) -> dict:
    return next(c for c in data["categories"] if c["slug"] == slug)


@pytest.mark.parametrize("slug", SLUGS)
def test_price_filter_last(session: Session, slug: str) -> None:
    """[FLT-2] `price` последним: ops `$gte`/`$lte`, values [], unit RUB, range = min/max цены CSV, целые — int."""
    data = get_all_filters(session)
    price = _cat(data, slug)["attributes"][-1]
    prices = [float(r["price"]) for r in csv_rows(slug)]
    assert list(price) == PRICE_ENTRY_KEYS
    assert price["key"] == "price"
    assert price["label"] == "Цена"
    assert price["key_alt"] == ["цена", "стоимость", "бюджет"]
    assert (price["type"], price["unit"], price["applies_when"]) == ("num", "RUB", None)
    assert price["ops"] == ["$gte", "$lte"]
    assert price["values"] == []
    assert price["range"] == {"min": min(prices), "max": max(prices)}
    for bound in price["range"].values():
        if float(bound).is_integer():
            assert isinstance(bound, int), bound
    assert [a["key"] for a in _cat(data, slug)["attributes"]].count("price") == 1


@pytest.mark.parametrize("slug", SLUGS)
def test_ops_per_type(session: Session, slug: str) -> None:
    """[FLT-3] `num` → 4 операции, остальные → `$eq`, `$in`; `ops` стоит перед range/values."""
    attrs = _cat(get_all_filters(session), slug)["attributes"]
    types = {a["key"]: a["type"] for a in category_yaml(slug)["attributes"]}
    for attr in attrs[:-1]:
        assert attr["type"] == types[attr["key"]]
        assert attr["ops"] == (NUM_OPS if attr["type"] == "num" else SCALAR_OPS), attr["key"]
        keys = list(attr)
        assert keys[: keys.index("ops") + 1] == ["key", "label", "key_alt", "type", "unit", "applies_when", "ops"]


def test_category_list(session: Session) -> None:
    """[FLT-4] 5 категорий в порядке slug, `product_count` = строки CSV."""
    items = category_list(refresh_filters(session))
    assert [i["slug"] for i in items] == list(SLUGS)
    for item in items:
        assert list(item) == ["slug", "label", "slug_alt", "product_count"]
        assert item["product_count"] == len(csv_rows(item["slug"])) == EXPECTED_ROWS[item["slug"]]
        cfg = category_yaml(item["slug"])
        assert item["label"] == cfg["label"]


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


@pytest.mark.parametrize("module", ["filters", "query", "taxonomy", "executor", "tools", "schemas"])
def test_no_yaml_or_dev_at_runtime(module: str) -> None:
    """[TAX-7] runtime-код каталога не читает YAML и не импортирует `dev` (статическая проверка)."""
    names = _imports(PROJECT_ROOT / "src" / "catalog" / f"{module}.py")
    assert not {n for n in names if n.split(".")[0] in ("dev", "yaml", "tests", "scripts")}, names
