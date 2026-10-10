"""Общие фикстуры S0-B: БД с полным импортом реальных CSV и собранная по ней таксономия.

Хелперы — в `catalog_testlib.py` (отдельное имя, чтобы не пересекаться с `tests/hooks/conftest.py`).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from catalog_testlib import imported_engine
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from catalog.filters import refresh_filters
from catalog.taxonomy import Taxonomy, load_taxonomy
from catalog.tools import ToolContext
from dev.catalog_build.taxonomy_build import build_taxonomy, write_taxonomy


@pytest.fixture(scope="session")
def engine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    """Общая БД с полным импортом; тесты её не меняют."""
    eng = imported_engine(tmp_path_factory.mktemp("db") / "catalog.db")
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine) as s:
        yield s


@pytest.fixture(scope="session")
def tax_dir(engine: Engine, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("taxonomy")
    with Session(engine) as s:
        write_taxonomy(build_taxonomy(s), out)
    return out


@pytest.fixture(scope="session")
def tax(tax_dir: Path) -> Taxonomy:
    return load_taxonomy(tax_dir / "taxonomy.json")


@pytest.fixture(scope="session")
def ctx(engine: Engine) -> ToolContext:
    """Контекст инструментов S1: фабрика сессий + таксономия из `refresh_filters`."""
    with Session(engine) as s:
        return ToolContext(sessionmaker(engine), refresh_filters(s))
