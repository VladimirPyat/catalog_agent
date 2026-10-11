"""Helpers for deterministic S2 agent tests: mini taxonomy + stubbed catalog tools + FakeLLM."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from agent.config import AgentConfig
from agent.orchestrator import AgentRuntime
from catalog.taxonomy import Taxonomy
from catalog.tools import ToolContext
from llm.client import ToolCall
from llm.fake import FakeLLMClient, ScriptedTurn

SLUGS = ("cpu", "gpu", "motherboard", "ram", "storage")
LABELS = {
    "cpu": "Процессоры",
    "gpu": "Видеокарты",
    "motherboard": "Материнские платы",
    "ram": "Оперативная память",
    "storage": "Накопители",
}


def mini_taxonomy() -> Taxonomy:
    """MVP slugs with one enum attr each — enough for classify/search prompts and tool schemas."""
    cats = []
    for slug in SLUGS:
        cats.append(
            {
                "slug": slug,
                "label": LABELS[slug],
                "slug_alt": [],
                "product_count": 50,
                "attributes": [
                    {
                        "key": "brand",
                        "label": "Бренд",
                        "key_alt": [],
                        "type": "enum",
                        "unit": None,
                        "applies_when": None,
                        "ops": ["$eq", "$in"],
                        "values": [{"value": "Intel", "count": 10}, {"value": "AMD", "count": 10}],
                    },
                    {
                        "key": "price",
                        "label": "Цена",
                        "key_alt": [],
                        "type": "num",
                        "unit": "RUB",
                        "applies_when": None,
                        "ops": ["$gte", "$lte"],
                        "range": {"min": 100, "max": 100000},
                        "values": [],
                    },
                ],
                "card_attributes": [],
            }
        )
    return Taxonomy.model_validate(
        {
            "version": 1,
            "source": "test",
            "price_list_date": "2026-10-06",
            "categories": cats,
        }
    )


def dummy_tool_ctx(tax: Taxonomy | None = None) -> ToolContext:
    """ToolContext whose session factory is never used when run_tool is stubbed."""
    factory = MagicMock(name="session_factory")
    return ToolContext(session_factory=factory, taxonomy=tax or mini_taxonomy())


def classify_turn(disposition: str, category: str | None) -> ScriptedTurn:
    payload = {"disposition": disposition, "category": category}
    return ScriptedTurn(content=json.dumps(payload, ensure_ascii=False))


def tool_turn(*calls: tuple[str, dict[str, Any]]) -> ScriptedTurn:
    tcs = [
        ToolCall(id=f"tc{i}", name=name, arguments=json.dumps(args, ensure_ascii=False))
        for i, (name, args) in enumerate(calls)
    ]
    return ScriptedTurn(content=None, tool_calls=tcs)


def finish_args(
    *,
    reason: str = "goal_reached",
    outcome: str = "results",
    clarify_reason: str | None = None,
) -> dict[str, Any]:
    return {"reason": reason, "outcome": outcome, "clarify_reason": clarify_reason}


@dataclass
class StubCatalog:
    """Scripted catalog tool results keyed by call order (or by tool name queue)."""

    by_name: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    calls: list[tuple[str, Any]] = field(default_factory=list)

    def queue(self, name: str, *results: dict[str, Any]) -> None:
        self.by_name.setdefault(name, []).extend(results)

    def __call__(self, name: Any, args: Any, ctx: ToolContext) -> dict[str, Any]:
        self.calls.append((str(name), args))
        queue = self.by_name.get(str(name), [])
        if not queue:
            raise AssertionError(f"StubCatalog: unexpected tool {name!r} args={args!r}")
        return queue.pop(0)

    def names(self) -> list[str]:
        return [n for n, _ in self.calls]


def _parse_tool_args(args: Any) -> dict[str, Any]:
    if isinstance(args, dict):
        return args
    if isinstance(args, str | bytes):
        try:
            payload = json.loads(args)
        except json.JSONDecodeError:
            return {}
        return payload if isinstance(payload, dict) else {}
    return {}


@dataclass
class PackCountStub:
    """Live-pack stub: every SF returns the configured exact count; GP returns 1..N ids.

    Count is fixed per turn (LLM may call SF more than once — all get the same count).
    Applied echoes the model filters when non-empty; otherwise uses `default_applied`.
    """

    count: int
    default_applied: dict[str, Any] = field(default_factory=lambda: {"price": {"$gte": 0}})
    max_ids: int = 20
    calls: list[tuple[str, Any]] = field(default_factory=list)
    last_category: str | None = None
    last_applied: dict[str, Any] = field(default_factory=dict)
    last_count: int | None = None

    def set_count(self, count: int) -> None:
        self.count = count

    def names(self) -> list[str]:
        return [n for n, _ in self.calls]

    def llm_tool_names(self) -> list[str]:
        """Catalog tool names only (excludes code-side ensure if tracked the same)."""
        return self.names()

    def __call__(self, name: Any, args: Any, ctx: ToolContext) -> dict[str, Any]:
        tool = str(name)
        self.calls.append((tool, args))
        payload = _parse_tool_args(args)
        category = payload.get("category") if isinstance(payload.get("category"), str) else self.last_category
        filters = payload.get("filters")
        applied = filters if isinstance(filters, dict) and filters else dict(self.default_applied)

        if tool == "search_with_filters":
            self.last_category = category
            self.last_applied = applied
            self.last_count = self.count
            return search_found(category or "cpu", self.count, applied)

        if tool == "get_products":
            # Preserve SF count in memory (policy thresholds); only ids are capped by max_ids.
            total = int(self.last_count if self.last_count is not None else self.count)
            ids = list(range(1, min(max(total, 0), self.max_ids) + 1)) if total > 0 else []
            cat = category or self.last_category or "cpu"
            app = applied if isinstance(filters, dict) and filters else self.last_applied
            return {
                "status": "found" if ids else "not_found",
                "category": cat,
                "applied": app,
                "count": total,
                "ids": ids,
                "truncated": total > self.max_ids,
                "errors": [],
            }

        if tool == "get_options":
            cat = category or self.last_category or "cpu"
            app = applied if isinstance(filters, dict) and filters else self.last_applied
            # Preserve SF count — options_ok defaults count=0 and must not wipe too_many memory.
            total = int(self.last_count if self.last_count is not None else self.count)
            result = options_ok(cat, app)
            result["count"] = total
            return result

        if tool == "filters_by_category":
            return {
                "status": "ok",
                "category": category,
                "label": category,
                "product_count": self.count,
                "filters": [],
                "errors": [],
            }

        raise AssertionError(f"PackCountStub: unexpected tool {tool!r}")


def search_found(category: str, count: int, applied: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "status": "found" if count > 0 else "empty",
        "category": category,
        "applied": applied if applied is not None else {"brand": {"$eq": "Intel"}},
        "count": count,
        "errors": [],
    }


def products_found(
    category: str,
    ids: list[int],
    applied: dict[str, Any] | None = None,
    *,
    count: int | None = None,
) -> dict[str, Any]:
    total = count if count is not None else len(ids)
    return {
        "status": "found" if ids else "not_found",
        "category": category,
        "applied": applied if applied is not None else {},
        "count": total,
        "ids": list(ids),
        "truncated": total > len(ids),
        "errors": [],
    }


def options_ok(category: str, applied: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "status": "ok",
        "category": category,
        "applied": applied if applied is not None else {},
        "count": 0,
        "options": [{"label": "Intel", "value": "Intel", "count": 10}],
        "errors": [],
    }


@contextmanager
def stub_run_tool(monkeypatch: pytest.MonkeyPatch, stub: StubCatalog) -> Iterator[StubCatalog]:
    monkeypatch.setattr("agent.orchestrator.run_tool", stub)
    yield stub


def make_runtime(
    *,
    classify: FakeLLMClient,
    search: FakeLLMClient,
    single: FakeLLMClient | None = None,
    mode: str = "dual",
    traces_dir: Path,
    config: AgentConfig | None = None,
    tool_ctx: ToolContext | None = None,
) -> AgentRuntime:
    cfg = config or AgentConfig(
        mode=mode,  # type: ignore[arg-type]
        max_results=10,
        max_ids=20,
        step_cap=6,
        json_retries=2,
    )
    # AgentConfig.mode is literal; rebuild if needed
    if cfg.mode != mode:
        cfg = cfg.model_copy(update={"mode": mode})
    return AgentRuntime(
        tool_ctx=tool_ctx or dummy_tool_ctx(),
        config=cfg,
        classify_client=classify,
        search_client=search,
        single_client=single,
        traces_dir=traces_dir,
    )


def assert_trace_written(traces_dir: Path, trace_id: str) -> dict[str, Any]:
    files = sorted(traces_dir.glob("*.jsonl"))
    assert files, "expected a JSONL trace file"
    found: dict[str, Any] | None = None
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("trace_id") == trace_id:
                found = rec
    assert found is not None, f"trace_id {trace_id} not in {traces_dir}"
    return found
