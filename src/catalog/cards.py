"""Проекция полных строк товаров в карточки UI по `config/cards.yaml`.

Не входит в `tool_schemas`; вызывается кодом (веб / ChatService). Eval
использует `products_by_ids` напрямую.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from catalog.lookup import products_by_ids
from core.yaml_load import load_yaml

CARDS_CONFIG_PATH = Path("config/cards.yaml")

# Top-level product keys that may appear in `fields` (id is always added separately).
_ALLOWED_FIELDS = frozenset(
    {
        "source_id",
        "category",
        "name",
        "model_code",
        "price",
        "availability",
    }
)


def _load_cards_config(path: Path | str = CARDS_CONFIG_PATH) -> dict[str, Any]:
    """Load and lightly validate `config/cards.yaml`."""
    raw = load_yaml(path)
    if not isinstance(raw, dict):
        raise ValueError(f"cards config must be a mapping: {path}")
    defaults = raw.get("defaults")
    if not isinstance(defaults, dict):
        raise ValueError(f"cards config missing defaults mapping: {path}")
    fields = defaults.get("fields")
    if not isinstance(fields, list) or not all(isinstance(f, str) for f in fields):
        raise ValueError(f"cards defaults.fields must be a list of strings: {path}")
    unknown = [f for f in fields if f not in _ALLOWED_FIELDS]
    if unknown:
        raise ValueError(f"cards defaults.fields unknown keys {unknown}: {path}")
    attr_keys = defaults.get("attribute_keys")
    if not isinstance(attr_keys, list) or not all(isinstance(k, str) for k in attr_keys):
        raise ValueError(f"cards defaults.attribute_keys must be a list of strings: {path}")
    categories = raw.get("categories", {})
    if categories is None:
        categories = {}
    if not isinstance(categories, dict):
        raise ValueError(f"cards categories must be a mapping: {path}")
    for slug, cat in categories.items():
        if not isinstance(cat, dict):
            raise ValueError(f"cards categories.{slug} must be a mapping: {path}")
        if "fields" in cat:
            cat_fields = cat["fields"]
            if not isinstance(cat_fields, list) or not all(
                isinstance(f, str) for f in cat_fields
            ):
                raise ValueError(
                    f"cards categories.{slug}.fields must be a list of strings: {path}"
                )
            bad = [f for f in cat_fields if f not in _ALLOWED_FIELDS]
            if bad:
                raise ValueError(
                    f"cards categories.{slug}.fields unknown keys {bad}: {path}"
                )
        if "attribute_keys" in cat:
            cat_attrs = cat["attribute_keys"]
            if not isinstance(cat_attrs, list) or not all(
                isinstance(k, str) for k in cat_attrs
            ):
                raise ValueError(
                    f"cards categories.{slug}.attribute_keys must be a list of strings: "
                    f"{path}"
                )
    return raw


def _category_projection(
    config: Mapping[str, Any], category: str
) -> tuple[list[str], list[str]]:
    """Resolve fields and attribute_keys for a category slug."""
    defaults = config["defaults"]
    cat = (config.get("categories") or {}).get(category) or {}
    fields = cat.get("fields", defaults["fields"])
    attribute_keys = cat.get("attribute_keys", defaults["attribute_keys"])
    return list(fields), list(attribute_keys)


def _project_card(
    product: Mapping[str, Any], fields: Sequence[str], attribute_keys: Sequence[str]
) -> dict[str, Any]:
    """Build one public card dict; `source_id` only if listed in fields."""
    card: dict[str, Any] = {"id": product["id"]}
    for key in fields:
        card[key] = product.get(key)
    attrs_src = product.get("attributes") or {}
    if not isinstance(attrs_src, Mapping):
        attrs_src = {}
    attributes: dict[str, Any] = {}
    for key in attribute_keys:
        if key in attrs_src:
            attributes[key] = attrs_src[key]
    card["attributes"] = attributes
    return card


def cards_by_ids(session: Session, ids: Sequence[int]) -> list[dict[str, Any]]:
    """Вернуть карточки товаров по внутренним id в том же порядке.

    Берёт полные строки через `products_by_ids` и проецирует поля по
    `config/cards.yaml`. Пустой вход — `[]`. Неизвестный или мягко
    удалённый id — `LookupError` (как у lookup). `source_id` в карточке
    появляется только если он перечислен в `fields` конфига.
    """
    if not ids:
        return []
    products = products_by_ids(session, ids)
    config = _load_cards_config()
    cards: list[dict[str, Any]] = []
    for product in products:
        fields, attribute_keys = _category_projection(config, product["category"])
        cards.append(_project_card(product, fields, attribute_keys))
    return cards
