"""[S4-BUG/repair-tool-args] repair_json_args only appends missing closers at the end of the string."""

from __future__ import annotations

import json

import pytest

from llm.tool_args import repair_json_args

QWEN_RAW = (
    '{"category": "motherboard", "filters": {"platform": {"$eq": "Intel"}, "socket": {"$eq": "LGA1700"}, '
    '"memory_type": {"$eq": "DDR5"}, "price": {"$lte": 8000}}'
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (QWEN_RAW, json.loads(QWEN_RAW + "}")),
        ('{"a": {"b": 1', {"a": {"b": 1}}),
        ('{"category": "cpu", "filters": {"brand": {"$in": ["Intel", "AMD"', {
            "category": "cpu",
            "filters": {"brand": {"$in": ["Intel", "AMD"]}},
        }),
        ('{"q": "a{b"', {"q": "a{b"}),
        ('{"q": "a\\"{[b"', {"q": 'a"{[b'}),
        ('{"a": 1, "b": [1, 2],  \n', {"a": 1, "b": [1, 2]}),
    ],
)
def test_repairs_missing_closers(raw: str, expected: dict[str, object]) -> None:
    fixed, repaired = repair_json_args(raw)
    assert repaired is True
    assert json.loads(fixed) == expected


@pytest.mark.parametrize("raw", ['{"a": 1}', "[1, 2]", '"x"', "{}"])
def test_valid_json_unchanged(raw: str) -> None:
    assert repair_json_args(raw) == (raw, False)


@pytest.mark.parametrize(
    "raw",
    [
        '{"category": "cp',
        '{"a": "x\\',
        '{"a": 1}}',
        '{"a": 1} trailing',
        '{"a": [1, 2}',
        '{"a": ',
        '{"a"',
        "[1, 2",
        "",
        "not json",
    ],
)
def test_not_repaired(raw: str) -> None:
    assert repair_json_args(raw) == (raw, False)
