"""Чтение сводки трассировки хода из JSONL (сегодня / вчера)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from core.settings import PROJECT_ROOT

logger = logging.getLogger(__name__)

_SUMMARY_KEYS = (
    "trace_id",
    "status",
    "reason",
    "category",
    "applied",
    "count",
    "classifier",
    "tool_events",
    "usage",
    "state_before",
    "state_after",
)

_SECRET_FRAGMENTS = ("api_key", "apikey", "authorization", "password", "secret", "token")


def _compact_tool_result(result: Any) -> Any:
    """Сжать результат инструмента (как в оркестраторе); без больших списков id."""
    if not isinstance(result, dict):
        return result
    keys = (
        "status",
        "category",
        "count",
        "applied",
        "errors",
        "truncated",
        "product_count",
        "too_many",
        "within_limit",
        "error",
        "detail",
    )
    out: dict[str, Any] = {k: result[k] for k in keys if k in result}
    if "ids" in result:
        ids = result["ids"] or []
        out["ids_len"] = len(ids)
        if isinstance(ids, list) and len(ids) <= 8:
            out["ids"] = ids
    if "options" in result:
        opts = result["options"] or []
        out["options_len"] = len(opts)
    return out


def _scrub(value: Any) -> Any:
    """Убрать потенциальные секреты из вложенных структур."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            key_l = str(key).lower()
            if any(frag in key_l for frag in _SECRET_FRAGMENTS):
                cleaned[key] = "[redacted]"
            else:
                cleaned[key] = _scrub(item)
        return cleaned
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    return value


def _compact_tool_events(events: Any) -> list[dict[str, Any]]:
    if not isinstance(events, list):
        return []
    out: list[dict[str, Any]] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        entry: dict[str, Any] = {
            "name": event.get("name", ""),
            "arguments": _scrub(event.get("arguments") or {}),
            "result": _compact_tool_result(event.get("result")),
        }
        out.append(entry)
    return out


def _day_files(traces_dir: Path) -> list[Path]:
    now = datetime.now(UTC)
    names = [
        now.strftime("%Y%m%d") + ".jsonl",
        (now - timedelta(days=1)).strftime("%Y%m%d") + ".jsonl",
    ]
    return [traces_dir / name for name in names]


def read_trace_summary(trace_id: str, traces_dir: Path | str) -> dict[str, Any] | None:
    """Найти строку `trace_id` в JSONL сегодня/вчера; вернуть сводку или None."""
    if not trace_id or not isinstance(trace_id, str):
        return None
    directory = Path(traces_dir)
    if not directory.is_absolute():
        directory = PROJECT_ROOT / directory
    if not directory.is_dir():
        return None

    for path in _day_files(directory):
        if not path.is_file():
            continue
        try:
            with path.open(encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    if record.get("trace_id") != trace_id:
                        continue
                    # Always expose optional keys so Jinja StrictUndefined
                    # templates can safely read last_trace.category etc.
                    summary: dict[str, Any] = {
                        key: None for key in _SUMMARY_KEYS
                    }
                    summary["tool_events"] = []
                    for key in _SUMMARY_KEYS:
                        if key not in record:
                            continue
                        if key == "tool_events":
                            summary[key] = _compact_tool_events(record[key])
                        else:
                            summary[key] = _scrub(record[key])
                    summary["trace_id"] = record.get("trace_id") or trace_id
                    return summary
        except OSError:
            logger.exception("failed reading trace file %s", path)
    return None
