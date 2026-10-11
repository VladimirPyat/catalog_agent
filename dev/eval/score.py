"""Скоринг ходов eval и операторы мутации (для offline-тестов)."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Literal

from catalog.taxonomy import Taxonomy, validate_filters

from .dataset import DatasetRow, parse_skus

MutationKind = Literal[
    "drop_filter",
    "replace_filter_value",
    "change_category",
    "change_status",
    "change_reason",
    "flip_get_products",
    "remove_sku",
    "add_sku",
]


def _as_floatish(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return float(value)
    return value


def scoring_form(filters: dict[str, Any]) -> dict[str, Any]:
    """Канон для сравнения: `$in` из одного значения ≡ `$eq`; `$in` как frozenset; числа → float."""
    out: dict[str, Any] = {}
    for key in sorted(filters):
        ops = filters[key]
        if not isinstance(ops, dict):
            out[key] = ops
            continue
        new_ops: dict[str, Any] = {}
        for op, val in ops.items():
            if op == "$in":
                items = [_as_floatish(x) for x in list(val)]
                if len(items) == 1:
                    new_ops["$eq"] = items[0]
                else:
                    new_ops["$in"] = frozenset(items)
            else:
                new_ops[op] = _as_floatish(val)
        out[key] = new_ops
    return out


def canonicalize_filters(
    tax: Taxonomy,
    category: str | None,
    filters: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Валидатор + scoring_form; при ошибке/`None` категории — `None`."""
    if not category:
        return scoring_form(filters or {})
    raw = filters if filters is not None else {}
    result = validate_filters(tax, category, raw)
    if not result.ok:
        return None
    return scoring_form(dict(result.filters or {}))


def filters_equal(
    tax: Taxonomy,
    category: str | None,
    left: dict[str, Any] | None,
    right: dict[str, Any] | None,
) -> bool:
    """Сравнение фильтров в канонической форме."""
    a = canonicalize_filters(tax, category, left)
    b = canonicalize_filters(tax, category, right)
    if a is None or b is None:
        return False
    return a == b


def filter_key_prf(
    expected: dict[str, Any],
    actual: dict[str, Any],
) -> tuple[float, float]:
    """Precision/recall по ключам фильтров (без значений)."""
    exp_keys = set(expected)
    act_keys = set(actual)
    if not exp_keys and not act_keys:
        return 1.0, 1.0
    if not act_keys:
        return 0.0, 0.0 if exp_keys else 1.0
    if not exp_keys:
        return 0.0, 1.0
    inter = exp_keys & act_keys
    precision = len(inter) / len(act_keys)
    recall = len(inter) / len(exp_keys)
    return precision, recall


def jaccard(a: set[str], b: set[str]) -> float:
    """Коэффициент Жаккара для двух множеств SKU."""
    if not a and not b:
        return 1.0
    union = a | b
    if not union:
        return 1.0
    return len(a & b) / len(union)


def set_prf(expected: set[str], actual: set[str]) -> tuple[float, float]:
    """Precision/recall множеств SKU."""
    if not expected and not actual:
        return 1.0, 1.0
    if not actual:
        return 0.0, 0.0 if expected else 1.0
    if not expected:
        return 0.0, 1.0
    inter = expected & actual
    return len(inter) / len(actual), len(inter) / len(expected)


@dataclass
class TurnScore:
    """Результаты проверок одного хода."""

    case_id: str
    turn: int
    status_ok: bool | None = None
    classifier_ok: bool | None = None
    filters_ok: bool | None = None
    filter_key_precision: float | None = None
    filter_key_recall: float | None = None
    gp_ok: bool | None = None
    set_ok: bool | None = None
    jaccard: float | None = None
    precision: float | None = None
    recall: float | None = None
    delivered_ok: bool | None = None
    turn_pass: bool = False
    run_error: str | None = None
    disagreement: bool = False
    details: dict[str, Any] = field(default_factory=dict)

    def applicable_passed(self) -> bool:
        """Все неприменимые (`None`) игнорируются; `False` валит ход."""
        for value in (
            self.status_ok,
            self.classifier_ok,
            self.filters_ok,
            self.gp_ok,
            self.set_ok,
            self.delivered_ok,
        ):
            if value is False:
                return False
        return self.run_error is None


def score_turn(
    expected: DatasetRow,
    actual: dict[str, Any],
    *,
    tax: Taxonomy | None = None,
    max_ids: int = 20,
) -> TurnScore:
    """Скоринг одного хода по контракту `eval_dataset`."""
    score = TurnScore(case_id=expected.case_id, turn=expected.turn)
    run_error = actual.get("run_error") or actual.get("error")
    if run_error:
        score.run_error = str(run_error)
        score.turn_pass = False
        return score

    reply = actual.get("reply") or {}
    status = reply.get("status")
    reason = reply.get("reason") or ""
    score.status_ok = status == expected.exp_status and (reason or "") == (expected.exp_reason or "")

    if expected.exp_disposition:
        clf = actual.get("classifier") or {}
        score.classifier_ok = (clf.get("disposition") or "") == expected.exp_disposition and (
            clf.get("category") or ""
        ) == (expected.exp_category or "")

    if expected.is_search():
        applied = reply.get("applied") or actual.get("applied") or {}
        if tax is not None:
            score.filters_ok = filters_equal(tax, expected.exp_category, expected.exp_filters, applied)
            canon_exp = canonicalize_filters(tax, expected.exp_category, expected.exp_filters) or {}
            canon_act = canonicalize_filters(tax, expected.exp_category, applied) or {}
            # key PRF on raw keys before scoring_form collapse is fine
            p, r = filter_key_prf(expected.exp_filters, applied if isinstance(applied, dict) else {})
            score.filter_key_precision = p
            score.filter_key_recall = r
            score.details["exp_filters_canon"] = _jsonable(canon_exp)
            score.details["act_filters_canon"] = _jsonable(canon_act)
        else:
            score.filters_ok = expected.exp_filters == applied

        gp_called = bool(actual.get("get_products_called"))
        if expected.exp_get_products == "yes":
            score.gp_ok = gp_called
        elif expected.exp_get_products == "no":
            score.gp_ok = not gp_called

        exp_set = set(expected.exp_skus)
        matched = set(actual.get("matched_skus") or [])
        score.set_ok = matched == exp_set
        score.jaccard = jaccard(exp_set, matched)
        pr, rc = set_prf(exp_set, matched)
        score.precision = pr
        score.recall = rc

        if expected.exp_status == "results":
            delivered = set(actual.get("delivered_skus") or [])
            subset = delivered <= exp_set
            equal_when_small = True
            if expected.exp_count <= max_ids:
                equal_when_small = delivered == exp_set
            score.delivered_ok = subset and equal_when_small

        tool_ok = score.filters_ok is True and score.gp_ok is not False
        retrieval_ok = score.set_ok is True
        score.disagreement = tool_ok != retrieval_ok and score.filters_ok is not None

    score.turn_pass = score.applicable_passed()
    return score


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, frozenset):
        return sorted(_jsonable(x) for x in obj)
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_jsonable(x) for x in obj]
    return obj


def mutate_expected(row: DatasetRow, kind: MutationKind) -> DatasetRow:
    """Копия gold-метки с одной мутацией (для mutation check)."""
    m = copy.deepcopy(row)
    if kind == "drop_filter":
        if m.exp_filters:
            key = next(iter(m.exp_filters))
            del m.exp_filters[key]
    elif kind == "replace_filter_value":
        for _key, ops in m.exp_filters.items():
            for op, val in ops.items():
                if op == "$eq":
                    ops[op] = f"__mutated_{val}"
                    return m
                if op == "$in" and isinstance(val, list) and val:
                    val[0] = f"__mutated_{val[0]}"
                    return m
                if op in {"$gte", "$lte"} and isinstance(val, int | float):
                    ops[op] = float(val) + 1
                    return m
    elif kind == "change_category":
        m.exp_category = "cpu" if m.exp_category != "cpu" else "gpu"
    elif kind == "change_status":
        m.exp_status = "error" if m.exp_status != "error" else "results"
    elif kind == "change_reason":
        m.exp_reason = "rephrase" if m.exp_reason != "rephrase" else "empty"
    elif kind == "flip_get_products":
        if m.exp_get_products == "yes":
            m.exp_get_products = "no"
        elif m.exp_get_products == "no":
            m.exp_get_products = "yes"
        else:
            m.exp_get_products = "yes"
    elif kind == "remove_sku":
        if m.exp_skus:
            m.exp_skus = m.exp_skus[1:]
            m.exp_count = len(m.exp_skus)
    elif kind == "add_sku":
        m.exp_skus = [*m.exp_skus, "__mutated_sku__"]
        m.exp_count = len(m.exp_skus)
    else:
        raise ValueError(f"unknown mutation {kind!r}")
    return m


def mutate_actual(actual: dict[str, Any], kind: MutationKind) -> dict[str, Any]:
    """Копия prediction с одной мутацией."""
    m = copy.deepcopy(actual)
    reply = m.setdefault("reply", {})
    if kind == "drop_filter":
        applied = dict(reply.get("applied") or {})
        if applied:
            applied.pop(next(iter(applied)))
        reply["applied"] = applied
    elif kind == "replace_filter_value":
        applied = dict(reply.get("applied") or {})
        for _key, ops in applied.items():
            if isinstance(ops, dict):
                for op, val in ops.items():
                    if op == "$eq":
                        ops[op] = f"__mutated_{val}"
                        reply["applied"] = applied
                        return m
        reply["applied"] = {**(applied or {}), "__mut__": {"$eq": "x"}}
    elif kind == "change_category":
        reply["category"] = "cpu" if reply.get("category") != "cpu" else "gpu"
        clf = m.setdefault("classifier", {})
        clf["category"] = reply["category"]
    elif kind == "change_status":
        reply["status"] = "error" if reply.get("status") != "error" else "results"
    elif kind == "change_reason":
        reply["reason"] = "rephrase" if reply.get("reason") != "rephrase" else "empty"
    elif kind == "flip_get_products":
        m["get_products_called"] = not bool(m.get("get_products_called"))
    elif kind == "remove_sku":
        skus = list(m.get("matched_skus") or [])
        m["matched_skus"] = skus[1:] if skus else []
        delivered = list(m.get("delivered_skus") or [])
        m["delivered_skus"] = delivered[1:] if delivered else []
    elif kind == "add_sku":
        m["matched_skus"] = [*(m.get("matched_skus") or []), "__mutated_sku__"]
        m["delivered_skus"] = [*(m.get("delivered_skus") or []), "__mutated_sku__"]
    else:
        raise ValueError(f"unknown mutation {kind!r}")
    return m


def mutation_should_fail(kind: MutationKind) -> str:
    """Имя проверки, которую должна уронить мутация."""
    mapping = {
        "drop_filter": "filters_ok",
        "replace_filter_value": "filters_ok",
        "change_category": "classifier_ok",
        "change_status": "status_ok",
        "change_reason": "status_ok",
        "flip_get_products": "gp_ok",
        "remove_sku": "set_ok",
        "add_sku": "set_ok",
    }
    return mapping[kind]


def dumps_filters(filters: dict[str, Any] | None) -> str:
    """Стабильный JSON фильтров для CSV."""
    if not filters:
        return ""
    return json.dumps(filters, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def skus_from_field(value: Any) -> list[str]:
    """Нормализация поля SKU (список или `;`-строка)."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(x) for x in value]
    return parse_skus(str(value))
