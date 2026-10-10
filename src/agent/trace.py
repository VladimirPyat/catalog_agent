"""JSONL-трассировка: одна строка на пользовательский ход."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.settings import PROJECT_ROOT

DEFAULT_TRACES_DIR = PROJECT_ROOT / "data" / "traces"


def write_trace(
    record: dict[str, Any],
    *,
    traces_dir: Path | str = DEFAULT_TRACES_DIR,
) -> Path:
    """Дописывает одну JSON-строку в `traces_dir/YYYYMMDD.jsonl`. Ключи API не логировать."""
    directory = Path(traces_dir)
    if not directory.is_absolute():
        directory = PROJECT_ROOT / directory
    directory.mkdir(parents=True, exist_ok=True)
    day = datetime.now(UTC).strftime("%Y%m%d")
    path = directory / f"{day}.jsonl"
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    return path
