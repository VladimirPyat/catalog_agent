"""Офлайн-проверки помощников сборки каталога без чтения прайса."""

from __future__ import annotations

import re
from decimal import Decimal

import pytest

from dev.catalog_build import CatalogBuildError
from dev.catalog_build.extract import extract_category
from dev.catalog_build.prep import clean_name
from dev.catalog_build.schemas import CategoryConfig, FillEntry
from dev.catalog_build.text import fix_leading_dots, format_number
from dev.catalog_build.transforms import gpu_chip


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("RTX5060Ti", "RTX 5060 Ti"),
        ("GF210", "GT 210"),
        ("GT 730", "GT 730"),
        ("GTX1660Super", "GTX 1660 Super"),
        ("R5230", "R5 230"),
        ("RX9070", "RX 9070"),
    ],
)
def test_gpu_chip(raw: str, expected: str) -> None:
    assert gpu_chip(raw) == expected


def test_text_helpers() -> None:
    assert fix_leading_dots("SATA . 500Gb WD") == "SATA 500Gb WD"
    assert fix_leading_dots("Видеокарта .8Gb 1.92Tb") == "Видеокарта 8Gb 1.92Tb"
    assert format_number(Decimal("7200.0")) == "7200"
    assert format_number(Decimal("4096") * Decimal("0.0009765625")) == "4"
    assert format_number(Decimal("3.30")) == "3.3"


def test_clean_name() -> None:
    raw = "<123456> Видеокарта .8Gb PALIT  X (RTX5060) [NE7 | NE8]"
    assert clean_name(raw, re.compile(r"^<(\d{6})>\s*")) == (
        "Видеокарта 8Gb PALIT X (RTX5060)",
        "NE7 | NE8",
    )


def _cfg() -> CategoryConfig:
    return CategoryConfig.model_validate(
        {
            "slug": "demo",
            "slug_alt": [],
            "label": "Demo",
            "attributes": [
                {
                    "key": "kind",
                    "key_alt": [],
                    "label": "Kind",
                    "type": "enum",
                    "agent_filterable": True,
                    "rules": [{"source": "section", "pattern": "HDD", "value": "HDD"}],
                    "default": "SSD",
                },
                {
                    "key": "rpm",
                    "key_alt": [],
                    "label": "RPM",
                    "type": "num",
                    "unit": "rpm",
                    "agent_filterable": True,
                    "applies_when": {"kind": "HDD"},
                    "rules": [{"pattern": r"(\d{4})rpm"}],
                },
            ],
        }
    )


def _row(source_id: str, name: str, section: str) -> dict[str, str]:
    base = dict.fromkeys(
        ["source", "price_list_date", "category", "name_raw", "model_code", "price", "availability"],
        "",
    )
    return base | {"source_id": source_id, "name": name, "section_path": f"Root/{section}"}


def test_applies_when_and_fill() -> None:
    rows = [_row("000001", "Disk 7200rpm", "HDD"), _row("000002", "Disk", "HDD"),
            _row("000003", "Disk 5400rpm", "SSD")]
    fill = [FillEntry(source_id="000002", key="rpm", value=5400, note="test")]
    out, report, stats = extract_category(_cfg(), rows, fill)
    assert [r["rpm"] for r in out] == ["7200", "5400", ""]
    assert stats.coverage["rpm"].total == 2
    assert [(r["source_id"], r["status"]) for r in report] == [("000002", "filled_llm")]


def test_fill_for_unknown_row_fails() -> None:
    fill = [FillEntry(source_id="999999", key="rpm", value=1, note="x")]
    with pytest.raises(CatalogBuildError):
        extract_category(_cfg(), [_row("000001", "Disk", "HDD")], fill)


def test_unknown_config_key_fails() -> None:
    data = _cfg().model_dump(by_alias=True)
    data["attributes"][0]["colour"] = "x"
    with pytest.raises(ValueError):
        CategoryConfig.model_validate(data)
