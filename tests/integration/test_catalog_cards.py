"""Карточки UI: `cards_by_ids` проецирует `products_by_ids` через `config/cards.yaml`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from catalog_testlib import csv_rows, db_ids
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from catalog import cards as cards_mod
from catalog.cards import cards_by_ids
from catalog.lookup import products_by_ids
from db.orm import Product

UNKNOWN_ID = 10**9
DEFAULT_CARD_KEYS = ["id", "name", "price", "availability", "model_code", "attributes"]


@pytest.fixture(scope="module")
def ids_map(engine: Engine) -> dict[str, int]:
    return db_ids(engine)


def _write_cards_config(path: Path, data: dict[str, Any]) -> Path:
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def _patch_cards_config(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    """Force `cards_by_ids` to load the given YAML (default arg is bound at import)."""
    real_load = cards_mod._load_cards_config
    monkeypatch.setattr(cards_mod, "_load_cards_config", lambda _path=None: real_load(path))


def test_default_projection_matches_csv_and_hides_source_id(
    session: Session, ids_map: dict[str, int]
) -> None:
    """[CARDS-1] MVP-поля + пустые attributes; source_id/category нет; значения = CSV."""
    row = csv_rows("gpu")[0]
    product_id = ids_map[row["source_id"]]
    [card] = cards_by_ids(session, [product_id])

    assert list(card) == DEFAULT_CARD_KEYS
    assert "source_id" not in card
    assert "category" not in card
    assert card["id"] == product_id
    assert card["name"] == row["name"]
    assert card["model_code"] == (row["model_code"] or None)
    assert card["price"] == row["price"]
    assert isinstance(card["price"], str)
    assert card["availability"] == row["availability"]
    assert card["attributes"] == {}

    [full] = products_by_ids(session, [product_id])
    assert full["attributes"], "fixture row must have attributes to prove projection empties them"
    assert card["attributes"] != full["attributes"]


def test_order_duplicates_and_empty(session: Session, ids_map: dict[str, int]) -> None:
    """[CARDS-2] порядок и дубликаты сохраняются; пустой список → []."""
    assert cards_by_ids(session, []) == []

    a = ids_map[csv_rows("cpu")[0]["source_id"]]
    b = ids_map[csv_rows("gpu")[0]["source_id"]]
    c = ids_map[csv_rows("ram")[0]["source_id"]]
    ordered = [b, a, c, a, b]

    cards = cards_by_ids(session, ordered)
    assert [card["id"] for card in cards] == ordered
    assert all(list(card) == DEFAULT_CARD_KEYS for card in cards)
    assert all(card["attributes"] == {} for card in cards)


def test_unknown_id_raises(session: Session, ids_map: dict[str, int]) -> None:
    """[CARDS-3a] неизвестный id → LookupError с этим id."""
    known = ids_map[csv_rows("cpu")[0]["source_id"]]
    assert UNKNOWN_ID not in ids_map.values()
    with pytest.raises(LookupError) as exc:
        cards_by_ids(session, [known, UNKNOWN_ID])
    assert str(UNKNOWN_ID) in str(exc.value)


def test_soft_deleted_raises(session: Session, ids_map: dict[str, int]) -> None:
    """[CARDS-3b] soft-deleted product → LookupError с этим id."""
    product_id = ids_map[csv_rows("gpu")[0]["source_id"]]
    product = session.get(Product, product_id)
    assert product is not None and product.is_deleted is False
    product.is_deleted = True
    session.flush()
    try:
        with pytest.raises(LookupError) as exc:
            cards_by_ids(session, [product_id])
        assert str(product_id) in str(exc.value)
    finally:
        session.rollback()


def test_config_attribute_keys_projection(
    session: Session,
    ids_map: dict[str, int],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[CARDS-4] attribute_keys из конфига попадают в card.attributes; лишние отфильтрованы."""
    row = csv_rows("gpu")[0]
    product_id = ids_map[row["source_id"]]
    [full] = products_by_ids(session, [product_id])
    assert "brand" in full["attributes"]
    assert "gpu_model" in full["attributes"]

    cfg = _write_cards_config(
        tmp_path / "cards.yaml",
        {
            "defaults": {
                "fields": ["name", "price", "availability", "model_code"],
                "attribute_keys": [],
            },
            "categories": {
                "gpu": {"attribute_keys": ["brand", "gpu_model"]},
                "cpu": {"attribute_keys": []},
            },
        },
    )
    _patch_cards_config(monkeypatch, cfg)

    [card] = cards_by_ids(session, [product_id])
    assert card["attributes"] == {
        "brand": full["attributes"]["brand"],
        "gpu_model": full["attributes"]["gpu_model"],
    }
    assert set(card["attributes"]) <= set(full["attributes"])
    assert "source_id" not in card

    cpu_id = ids_map[csv_rows("cpu")[0]["source_id"]]
    [cpu_card] = cards_by_ids(session, [cpu_id])
    assert cpu_card["attributes"] == {}


def test_source_id_only_when_fields_opt_in(
    session: Session,
    ids_map: dict[str, int],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[CARDS-5] source_id отсутствует по умолчанию; появляется только при opt-in в fields."""
    row = csv_rows("ram")[0]
    product_id = ids_map[row["source_id"]]

    [default_card] = cards_by_ids(session, [product_id])
    assert "source_id" not in default_card

    cfg = _write_cards_config(
        tmp_path / "cards_with_source.yaml",
        {
            "defaults": {
                "fields": ["source_id", "name", "price", "availability", "model_code"],
                "attribute_keys": [],
            },
            "categories": {},
        },
    )
    _patch_cards_config(monkeypatch, cfg)

    [opt_in] = cards_by_ids(session, [product_id])
    assert opt_in["source_id"] == row["source_id"]
    assert opt_in["id"] == product_id
    assert opt_in["name"] == row["name"]
    assert opt_in["attributes"] == {}
