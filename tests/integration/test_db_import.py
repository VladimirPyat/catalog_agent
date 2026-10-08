"""Импорт CSV → БД: счётчики, значения, происхождение, идемпотентность, мягкое удаление, ошибки."""

from __future__ import annotations

import random
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest
from catalog_testlib import (
    CSV_DIR,
    EXPECTED_ROWS,
    SLUGS,
    attribute_columns,
    category_yaml,
    csv_rows,
    fill_entries,
    imported_engine,
    migrated_engine,
    read_header,
    write_rows,
)
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from db.orm import Attribute, Category, Product, ProductAttribute
from db.session import make_engine
from dev.catalog_build import CatalogBuildError
from dev.catalog_build.importer import run_import

EXPECTED_LLM = {"cpu": 48, "gpu": 44, "motherboard": 1, "ram": 0, "storage": 3}


def _products(session: Session, slug: str, *, deleted: bool | None = False) -> list[Product]:
    stmt = select(Product).join(Category).where(Category.slug == slug)
    if deleted is not None:
        stmt = stmt.where(Product.is_deleted.is_(deleted))
    return list(session.scalars(stmt))


def _value_counts(session: Session, slug: str) -> Counter[str]:
    rows = session.execute(
        select(Attribute.key, func.count())
        .join(ProductAttribute, ProductAttribute.attribute_id == Attribute.id)
        .join(Category, Attribute.category_id == Category.id)
        .where(Category.slug == slug)
        .group_by(Attribute.key)
    ).all()
    return Counter({k: c for k, c in rows})


def _copy_csv(tmp_path: Path, slug: str, rows: list[dict[str, str]], header: list[str] | None = None) -> Path:
    out = tmp_path / "csv"
    write_rows(out / f"{slug}.csv", header or read_header(CSV_DIR / f"{slug}.csv"), rows)
    return out


def _snapshot(engine: Engine) -> dict[str, tuple[Decimal, bool, object]]:
    with Session(engine) as s:
        return {p.source_id: (p.price, p.is_deleted, p.imported_at) for p in s.scalars(select(Product))}


@pytest.mark.parametrize("slug", SLUGS)
def test_row_counts_match_csv(session: Session, slug: str) -> None:
    """[IMP-1]"""
    products = _products(session, slug)
    assert len(products) == EXPECTED_ROWS[slug]
    assert {p.source_id for p in products} == {r["source_id"] for r in csv_rows(slug)}


def test_total_products(session: Session) -> None:
    """[IMP-1] всего 999 позиций."""
    assert session.scalar(select(func.count()).select_from(Product)) == 999


@pytest.mark.parametrize("slug", SLUGS)
def test_value_counts_match_non_empty_cells(session: Session, slug: str) -> None:
    """[IMP-2]"""
    rows = csv_rows(slug)
    expected = Counter({a["key"]: sum(1 for r in rows if r[col] != "") for a, col in attribute_columns(slug)})
    expected = +expected
    assert _value_counts(session, slug) == expected


@pytest.mark.parametrize("slug", SLUGS)
def test_sampled_products_match_csv(session: Session, slug: str) -> None:
    """[IMP-3] 20 случайных позиций (seed 0): поля товара и значения атрибутов."""
    rows = csv_rows(slug)
    sample = random.Random(0).sample(rows, 20)
    cols = attribute_columns(slug)
    for row in sample:
        p = session.scalars(select(Product).where(Product.source_id == row["source_id"])).one()
        assert p.name == row["name"]
        assert p.name_raw == row["name_raw"]
        assert p.model_code == (row["model_code"] or None)
        assert isinstance(p.price, Decimal) and p.price == Decimal(row["price"])
        assert p.availability == row["availability"]
        assert p.section_path == row["section_path"]
        assert p.price_list_date.isoformat() == row["price_list_date"]
        assert p.source == "1sm_price.xlsx"
        values = {v.attribute.key: v for v in p.values}
        for attr, col in cols:
            cell = row[col]
            if cell == "":
                assert attr["key"] not in values, (row["source_id"], attr["key"])
                continue
            v = values[attr["key"]]
            assert v.value_str == cell
            if attr["type"] == "num":
                assert v.value_num == float(cell)
                assert v.unit == attr.get("unit")
            elif attr["type"] == "bool":
                assert cell in {"true", "false"}
                assert v.value_num == (1.0 if cell == "true" else 0.0)
            else:
                assert v.value_num is None


def _applies_when(raw: dict[str, object] | None) -> dict[str, list[str]] | None:
    if not raw:
        return None
    return {k: (list(v) if isinstance(v, list) else [str(v)]) for k, v in raw.items()}


@pytest.mark.parametrize("slug", SLUGS)
def test_category_and_attribute_metadata(session: Session, slug: str) -> None:
    """[IMP-4] slug_alt, key_alt, agent_filterable, applies_when, unit — как в YAML."""
    cfg = category_yaml(slug)
    category = session.scalars(select(Category).where(Category.slug == slug)).one()
    assert category.slug_alt == cfg["slug_alt"]
    assert category.label == cfg["label"]
    db_attrs = {a.key: a for a in category.attributes}
    assert set(db_attrs) == {a["key"] for a in cfg["attributes"]}
    for a in cfg["attributes"]:
        attr = db_attrs[a["key"]]
        assert attr.key_alt == a.get("key_alt", [])
        assert attr.label == a["label"]
        assert attr.type == a["type"]
        assert attr.unit == a.get("unit")
        assert attr.agent_filterable == a["agent_filterable"]
        assert attr.applies_when == _applies_when(a.get("applies_when"))


@pytest.mark.parametrize("slug", SLUGS)
def test_origin_llm_matches_fill_files(session: Session, slug: str) -> None:
    """[IMP-5]"""
    rows = session.execute(
        select(Product.source_id, Attribute.key, ProductAttribute.origin)
        .join(ProductAttribute, ProductAttribute.product_id == Product.id)
        .join(Attribute, ProductAttribute.attribute_id == Attribute.id)
        .join(Category, Product.category_id == Category.id)
        .where(Category.slug == slug)
    ).all()
    llm = {(sid, key) for sid, key, origin in rows if origin == "llm"}
    assert len(llm) == EXPECTED_LLM[slug]
    fills = {(str(e["source_id"]), e["key"]) for e in fill_entries(slug)}
    assert llm <= fills
    assert {origin for _, _, origin in rows} <= {"rule", "llm"}


def test_reimport_is_noop(tmp_path: Path) -> None:
    """[IMP-6]"""
    engine = imported_engine(tmp_path / "db.sqlite3")
    before = _snapshot(engine)
    stats = run_import(engine, CSV_DIR)
    for slug, s in stats.items():
        assert (s.inserted, s.updated, s.restored) == (0, 0, 0), slug
        assert s.unchanged == s.rows == EXPECTED_ROWS[slug]
    assert _snapshot(engine) == before
    engine.dispose()


def test_missing_keep_mark_deleted_and_restore(tmp_path: Path) -> None:
    """[IMP-7]"""
    engine = imported_engine(tmp_path / "db.sqlite3")
    rows = csv_rows("gpu")
    gone = rows[5]["source_id"]
    csv_dir = _copy_csv(tmp_path, "gpu", [r for r in rows if r["source_id"] != gone])
    with Session(engine) as s:
        other_before = {slug: len(_products(s, slug)) for slug in SLUGS if slug != "gpu"}

    stats = run_import(engine, csv_dir, ["gpu"], missing="keep")["gpu"]
    assert stats.missing == [gone] and stats.marked_deleted == 0
    with Session(engine) as s:
        assert s.scalars(select(Product).where(Product.source_id == gone)).one().is_deleted is False

    stats = run_import(engine, csv_dir, ["gpu"], missing="mark-deleted")["gpu"]
    assert stats.missing == [gone] and stats.marked_deleted == 1
    with Session(engine) as s:
        deleted = [p.source_id for p in _products(s, "gpu", deleted=True)]
        assert deleted == [gone]
        assert s.scalars(select(Product).where(Product.source_id == gone)).one().values
        assert {slug: len(_products(s, slug)) for slug in other_before} == other_before

    stats = run_import(engine, CSV_DIR, ["gpu"])["gpu"]
    assert stats.restored == 1
    with Session(engine) as s:
        assert _products(s, "gpu", deleted=True) == []
        assert len(_products(s, "gpu")) == EXPECTED_ROWS["gpu"]
    engine.dispose()


def _mutate(case: str) -> tuple[str, list[str], list[dict[str, str]], str]:
    """Возвращает (slug, header, rows, ожидаемый фрагмент сообщения)."""
    slug = "cpu" if case in {"bool", "availability"} else "gpu"
    header = read_header(CSV_DIR / f"{slug}.csv")
    rows = [dict(r) for r in csv_rows(slug)]
    rows[0]["price"] = "1.00"  # earlier row changed: must not survive a failed import
    bad = rows[-1]
    if case == "extra_column":
        header = [*header, "extra_col"]
        for r in rows:
            r["extra_col"] = "x"
        return slug, header, rows, "extra_col"
    if case == "missing_column":
        header = [h for h in header if h != "vram_gb"]
        for r in rows:
            del r["vram_gb"]
        return slug, header, rows, "vram_gb"
    if case == "availability":
        bad["availability"] = "sold"
    elif case == "number":
        bad["vram_gb"] = "eight"
    elif case == "bool":
        bad["integrated_graphics"] = "yes"
    return slug, header, rows, bad["source_id"]


@pytest.mark.parametrize("case", ["extra_column", "missing_column", "availability", "number", "bool"])
def test_contract_errors_roll_back(tmp_path: Path, case: str) -> None:
    """[IMP-8] ошибка называет source_id/столбец; категория остаётся как до вызова."""
    engine = imported_engine(tmp_path / "db.sqlite3")
    slug, header, rows, needle = _mutate(case)
    csv_dir = _copy_csv(tmp_path, slug, rows, header)
    before = _snapshot(engine)
    with Session(engine) as s:
        values_before = _value_counts(s, slug)
    with pytest.raises(CatalogBuildError) as exc:
        run_import(engine, csv_dir, [slug])
    assert needle in str(exc.value)
    assert _snapshot(engine) == before
    with Session(engine) as s:
        assert _value_counts(s, slug) == values_before
    engine.dispose()


def test_import_requires_migrations(tmp_path: Path) -> None:
    """[IMP-9]"""
    engine = make_engine(f"sqlite:///{tmp_path / 'empty.sqlite3'}")
    with pytest.raises(CatalogBuildError, match="alembic upgrade head"):
        run_import(engine, CSV_DIR)
    engine.dispose()


def test_price_change_updates_one_row(tmp_path: Path) -> None:
    """[IMP-10]"""
    engine = migrated_engine(tmp_path / "db.sqlite3")
    run_import(engine, CSV_DIR, ["gpu"])
    before = _snapshot(engine)
    rows = [dict(r) for r in csv_rows("gpu")]
    target = rows[3]["source_id"]
    rows[3]["price"] = "12345.67"
    stats = run_import(engine, _copy_csv(tmp_path, "gpu", rows), ["gpu"])["gpu"]
    assert (stats.updated, stats.inserted, stats.unchanged) == (1, 0, EXPECTED_ROWS["gpu"] - 1)
    after = _snapshot(engine)
    assert after[target][0] == Decimal("12345.67")
    assert after[target][2] != before[target][2]
    assert {k: v for k, v in after.items() if k != target} == {k: v for k, v in before.items() if k != target}
    engine.dispose()
