"""Сборка каталога: прайс-лист → CSV по категориям с колонками фильтров.

Шаги: `prep` (прайс → общие колонки) и `extract` (атрибуты по правилам из
`config/categories/<slug>.yaml` + дозаполнение из `<slug>.fill.yaml`), затем
`import` (CSV → БД) и `taxonomy` (БД → `data/taxonomy/taxonomy.json`).
"""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"
PRICE_LIST_PROFILES_DIR = CONFIG_DIR / "price_lists"
CATEGORIES_DIR = CONFIG_DIR / "categories"

DEFAULT_BASE_DIR = PROJECT_ROOT / "data" / "tmp" / "catalog_base"
DEFAULT_FINAL_DIR = PROJECT_ROOT / "data" / "catalog_ready"
DEFAULT_REPORTS_DIR = DEFAULT_FINAL_DIR / "reports"
DEFAULT_TAXONOMY_DIR = PROJECT_ROOT / "data" / "taxonomy"


class CatalogBuildError(Exception):
    """Нарушение контракта входных данных или конфигурации; сборка останавливается."""
