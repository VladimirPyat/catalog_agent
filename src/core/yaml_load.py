"""Загрузка YAML-конфигов из корня проекта."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from core.settings import PROJECT_ROOT


def load_yaml(path: Path | str) -> Any:
    """Читает YAML; относительный путь — от корня проекта. Файл обязателен."""
    resolved = Path(path)
    if not resolved.is_absolute():
        resolved = PROJECT_ROOT / resolved
    if not resolved.is_file():
        raise FileNotFoundError(f"config not found: {resolved}")
    data = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    if data is None:
        raise ValueError(f"empty config: {resolved}")
    return data
