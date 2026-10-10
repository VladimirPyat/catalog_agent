"""Четыре инструмента каталога (контракт `tools_api`): фильтры категории, поиск, варианты, id товаров.

Каждая функция принимает сессию, таксономию и проверенные аргументы и возвращает
JSON-совместимый словарь. Ошибки ввода — `status: invalid` со списком `errors`;
ближайшего совпадения нет: при нуле или избытке результатов агент просит уточнить.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy.orm import Session

from catalog.query import (
    DEFAULT_AVAILABILITY_ORDER,
    PRICE_KEY,
    count_products,
    find_product_ids,
    json_number,
    price_range,
    value_counts,
)
from catalog.schemas import (
    FiltersByCategoryArgs,
    FiltersByCategoryResult,
    OptionDict,
    OptionsArgs,
    OptionsResult,
    ProductsArgs,
    ProductsResult,
    RangeDict,
    SearchArgs,
    SearchResult,
    ToolError,
    ValueCountDict,
)
from catalog.taxonomy import (
    FilterError,
    TaxAttribute,
    TaxCategory,
    Taxonomy,
    suggest_keys,
    validate_filters,
)

MAX_OPTION_VALUES = 20
MIN_OPTION_VALUES = 2

Applied = dict[str, dict[str, Any]]


def _errors(errors: Iterable[FilterError | ToolError]) -> list[dict[str, Any]]:
    return [ToolError.model_validate(e.model_dump()).model_dump() for e in errors]


def _unknown_category(tax: Taxonomy) -> ToolError:
    return ToolError(field="category", reason="unknown_category", allowed=[c.slug for c in tax.categories])


def _given_category(category: Any) -> str | None:
    return category if isinstance(category, str) else None


def invalid_filters_by_category(category: Any, errors: list[dict[str, Any]]) -> FiltersByCategoryResult:
    """Ответ `filters_by_category` со статусом `invalid`: неизвестные поля — `null`, списки пусты."""
    return {
        "status": "invalid",
        "category": _given_category(category),
        "label": None,
        "product_count": None,
        "filters": [],
        "errors": errors,
    }


def invalid_search(category: Any, errors: list[dict[str, Any]]) -> SearchResult:
    """Ответ `search_with_filters` со статусом `invalid`: запрос не выполнялся, `count` — `null`."""
    return {"status": "invalid", "category": _given_category(category), "applied": {}, "count": None, "errors": errors}


def invalid_options(category: Any, errors: list[dict[str, Any]]) -> OptionsResult:
    """Ответ `get_options` со статусом `invalid`: запрос не выполнялся, `count` — `null`."""
    return {
        "status": "invalid",
        "category": _given_category(category),
        "applied": {},
        "count": None,
        "options": [],
        "errors": errors,
    }


def invalid_products(category: Any, errors: list[dict[str, Any]]) -> ProductsResult:
    """Ответ `get_products` со статусом `invalid`: запрос не выполнялся, `count` и `truncated` — `null`."""
    return {
        "status": "invalid",
        "category": _given_category(category),
        "applied": {},
        "count": None,
        "ids": [],
        "truncated": None,
        "errors": errors,
    }


def _attribute_json(attr: TaxAttribute) -> dict[str, Any]:
    return attr.model_dump(mode="json", exclude_unset=True)


def filters_by_category(session: Session, tax: Taxonomy, args: FiltersByCategoryArgs) -> FiltersByCategoryResult:
    """Фильтры категории — атрибуты в форме `get_all_filters` (включая `price`)."""
    cat = tax.category(args.category)
    if cat is None:
        return invalid_filters_by_category(args.category, _errors([_unknown_category(tax)]))
    return {
        "status": "ok",
        "category": cat.slug,
        "label": cat.label,
        "product_count": cat.product_count,
        "filters": [_attribute_json(a) for a in cat.attributes],
        "errors": [],
    }


def _validate(tax: Taxonomy, args: SearchArgs) -> tuple[TaxCategory | None, Applied, list[dict[str, Any]]]:
    result = validate_filters(tax, args.category, args.filters)
    if not result.ok or result.filters is None:
        return None, {}, _errors(result.errors)
    cat = tax.category(args.category)
    return cat, result.filters, []


def search_with_filters(session: Session, tax: Taxonomy, args: SearchArgs) -> SearchResult:
    """Проверка фильтров и число подходящих товаров: `found` / `empty` / `invalid`."""
    cat, applied, errors = _validate(tax, args)
    if cat is None:
        return invalid_search(args.category, errors)
    count = count_products(session, cat.slug, applied)
    return {
        "status": "found" if count else "empty",
        "category": cat.slug,
        "applied": applied,
        "count": count,
        "errors": [],
    }


def _option(session: Session, slug: str, attr: TaxAttribute, filters: Applied) -> OptionDict:
    values: list[ValueCountDict] = []
    bounds: RangeDict | None = None
    if attr.key == PRICE_KEY:
        prices = price_range(session, slug, filters)
        if prices is not None:
            bounds = {"min": prices[0], "max": prices[1]}
    else:
        counts = value_counts(session, slug, filters, attr)
        if attr.type == "num":
            if counts:
                bounds = {"min": json_number(float(counts[0][0])), "max": json_number(float(counts[-1][0]))}
        else:
            counts = counts[:MAX_OPTION_VALUES]
        values = [{"value": v, "count": c} for v, c in counts]
    return {
        "key": attr.key,
        "label": attr.label,
        "type": attr.type,
        "unit": attr.unit,
        "values": values,
        "range": bounds,
    }


def _dedupe(items: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(items))


def get_options(session: Session, tax: Taxonomy, args: OptionsArgs) -> OptionsResult:
    """Варианты значений с числом товаров внутри текущего подмножества (для кнопок уточнения).

    Ключ из `keys`, который уже есть в фильтрах, считается без собственного фильтра.
    """
    cat, applied, errors = _validate(tax, args)
    target = tax.category(args.category)
    key_errors: list[ToolError] = []
    if target is not None and args.keys is not None:
        known = {a.key for a in target.attributes}
        key_errors = [
            ToolError(
                field=key,
                reason="unknown_key",
                allowed=[a.key for a in target.attributes],
                suggest=suggest_keys(target, key),
            )
            for key in _dedupe(args.keys)
            if key not in known
        ]
    if cat is None or key_errors:
        return invalid_options(args.category, errors + _errors(key_errors))

    listed = args.keys is not None
    keys = (
        _dedupe(args.keys)
        if args.keys is not None
        else [a.key for a in cat.attributes if a.key not in applied and a.key != PRICE_KEY]
    )
    options: list[OptionDict] = []
    for key in keys:
        attr = cat.attribute(key)
        if attr is None:
            continue
        subset = {k: v for k, v in applied.items() if k != key}
        option = _option(session, cat.slug, attr, subset)
        if not listed and len(option["values"]) < MIN_OPTION_VALUES:
            continue
        options.append(option)
    count = count_products(session, cat.slug, applied)
    return {
        "status": "ok" if count else "empty",
        "category": cat.slug,
        "applied": applied,
        "count": count,
        "options": options,
        "errors": [],
    }


def get_products(
    session: Session,
    tax: Taxonomy,
    args: ProductsArgs,
    *,
    availability_order: Sequence[str] = DEFAULT_AVAILABILITY_ORDER,
) -> ProductsResult:
    """id товаров по фильтрам: в наличии → под заказ → нет в наличии, затем по цене и id."""
    cat, applied, errors = _validate(tax, args)
    if cat is None:
        return invalid_products(args.category, errors)
    count, ids = find_product_ids(
        session, cat.slug, applied, availability_order=availability_order, limit=args.limit
    )
    return {
        "status": "found" if ids else "not_found",
        "category": cat.slug,
        "applied": applied,
        "count": count,
        "ids": ids,
        "truncated": count > len(ids),
        "errors": [],
    }
