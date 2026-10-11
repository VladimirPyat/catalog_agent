"""Оркестратор: pre-gate → dual/single → шаблонный `AgentReply`."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from agent.config import AgentConfig, load_agent_config
from agent.gate import pre_agent_gate
from agent.models import AgentReply, ClassifierResult, FinishPayload, SessionState
from agent.policy import decide_from_memory, mark_clarify_used, options_for_reply, products_payload
from agent.templates import render_message
from agent.trace import DEFAULT_TRACES_DIR, write_trace
from catalog.filters import category_list
from catalog.tools import (
    GET_OPTIONS,
    GET_PRODUCTS,
    SEARCH_WITH_FILTERS,
    ToolContext,
    run_tool,
    tool_schemas,
)
from core.settings import PROJECT_ROOT
from llm.client import AssistantTurn, LLMClient, ToolCall, Usage
from llm.config import load_task_config
from llm.structured import StructuredParseError, complete_structured

logger = logging.getLogger(__name__)

FINISH_TOOL_NAME = "finish"
FINISH_CLASSIFY_TOOL_NAME = "finish_classify"

FINISH_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": FINISH_TOOL_NAME,
        "description": "End the search turn. Do not include a user-facing message.",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "enum": ["goal_reached", "max_attempts"]},
                "outcome": {"type": "string", "enum": ["results", "clarify"]},
                "clarify_reason": {
                    "anyOf": [
                        {"type": "string", "enum": ["too_many", "empty", "rephrase"]},
                        {"type": "null"},
                    ]
                },
            },
            "required": ["reason", "outcome"],
            "additionalProperties": False,
        },
    },
}

FINISH_CLASSIFY_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": FINISH_CLASSIFY_TOOL_NAME,
        "description": "Report classifier disposition and optional category slug.",
        "parameters": {
            "type": "object",
            "properties": {
                "disposition": {
                    "type": "string",
                    "enum": [
                        "ok",
                        "out_of_scope",
                        "category_unsupported",
                        "multiclass_unsupported",
                        "abuse_suspect",
                    ],
                },
                "category": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            },
            "required": ["disposition", "category"],
            "additionalProperties": False,
        },
    },
}

FinishReplyFn = Callable[..., AgentReply]
AddUsageFn = Callable[[Usage], None]


def _load_prompt(path: Path) -> str:
    resolved = path if path.is_absolute() else PROJECT_ROOT / path
    return resolved.read_text(encoding="utf-8")


def _fill(template: str, **blocks: str) -> str:
    out = template
    for key, value in blocks.items():
        out = out.replace("{{" + key + "}}", value)
    return out


def _categories_text(tax_list: list[dict[str, Any]]) -> str:
    return json.dumps(tax_list, ensure_ascii=False, indent=2)


def _filter_summary(tax: Any, category: str) -> str:
    cat = tax.category(category)
    if cat is None:
        return "[]"
    rows = [
        {
            "key": a.key,
            "label": a.label,
            "type": a.type,
            "ops": list(a.ops),
            "values_sample": [v.value for v in a.values[:12]],
        }
        for a in cat.attributes
    ]
    return json.dumps(rows, ensure_ascii=False, indent=2)


def _assistant_message(turn: AssistantTurn) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": "assistant", "content": turn.content}
    if turn.tool_calls:
        msg["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.name, "arguments": tc.arguments},
            }
            for tc in turn.tool_calls
        ]
    return msg


def _parse_finish(arguments: str) -> FinishPayload:
    return FinishPayload.model_validate(json.loads(arguments))


def _parse_classifier_args(arguments: str) -> ClassifierResult:
    return ClassifierResult.model_validate(json.loads(arguments))


def _extract_json(text: str) -> Any:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise
        return json.loads(text[start : end + 1])


def _tool_result_msg(tc: ToolCall, result: Any) -> dict[str, Any]:
    return {
        "role": "tool",
        "tool_call_id": tc.id,
        "content": json.dumps(result, ensure_ascii=False),
    }


def _compact_tool_result(result: dict[str, Any]) -> dict[str, Any]:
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
    )
    out = {k: result[k] for k in keys if k in result}
    if "ids" in result:
        out["ids_len"] = len(result["ids"] or [])
    if "options" in result:
        out["options_len"] = len(result["options"] or [])
    return out


def annotate_search_thresholds(result: dict[str, Any], max_results: int) -> dict[str, Any]:
    """Code-owned too_many / within_limit flags from agent max_results (LLM must not count)."""
    out = dict(result)
    if out.get("status") not in {"found", "empty"}:
        return out
    count = out.get("count")
    if not isinstance(count, int):
        out["too_many"] = None
        out["within_limit"] = None
        return out
    out["too_many"] = count > max_results
    out["within_limit"] = 0 < count <= max_results
    return out


def _allow_get_products(state: SessionState, config: AgentConfig) -> bool:
    """GP only when memory says we are delivering results (not first too_many / empty)."""
    count = state.count
    if count is None or count <= 0:
        return False
    if count > config.max_results and not state.clarify_used:
        return False
    return True


def _trace_called(trace: dict[str, Any], name: str) -> bool:
    return any(ev.get("name") == name for ev in trace.get("tool_events") or [])


def _reset_for_reclassify(state: SessionState) -> None:
    state.phase = "classify"
    state.category = None
    state.clarify_used = False
    state.ids = []
    state.options = []
    state.count = None
    state.applied = {}


def _normalize_refine_classifier(
    result: ClassifierResult,
    prior_category: str | None,
    taxonomy: Any,
) -> ClassifierResult:
    """Filter-only follow-ups often come back as out_of_scope — keep prior category."""
    if (
        result.disposition == "out_of_scope"
        and prior_category
        and taxonomy.category(prior_category) is not None
    ):
        return ClassifierResult(disposition="ok", category=prior_category)
    return result


@dataclass
class AgentRuntime:
    """Зависимости хода: инструменты каталога, клиенты LLM, конфиг."""

    tool_ctx: ToolContext
    config: AgentConfig
    classify_client: LLMClient
    search_client: LLMClient
    single_client: LLMClient | None = None
    traces_dir: Path = field(default_factory=lambda: DEFAULT_TRACES_DIR)
    classify_prompt_path: Path | None = None
    search_prompt_path: Path | None = None
    single_prompt_path: Path | None = None

    def __post_init__(self) -> None:
        if self.classify_prompt_path is None:
            self.classify_prompt_path = load_task_config("classify").prompt
        if self.search_prompt_path is None:
            self.search_prompt_path = load_task_config("search").prompt
        if self.single_prompt_path is None:
            try:
                self.single_prompt_path = load_task_config("single").prompt
            except (FileNotFoundError, ValueError):
                self.single_prompt_path = self.classify_prompt_path


def handle_turn(
    text: str,
    session: SessionState | None,
    ctx: AgentRuntime,
) -> AgentReply:
    """Публичная точка входа: один пользовательский ход → `AgentReply`."""
    started = time.perf_counter()
    trace_id = uuid.uuid4().hex
    state = session if session is not None else SessionState(mode=ctx.config.mode)
    state.mode = ctx.config.mode
    tax = ctx.tool_ctx.taxonomy
    cats = category_list(tax)
    categories_label = ", ".join(f"{c['label']} (`{c['slug']}`)" for c in cats)

    trace: dict[str, Any] = {
        "trace_id": trace_id,
        "user_text": text,
        "mode": ctx.config.mode,
        "prompt_versions": {
            "classify": Path(ctx.classify_prompt_path or "").name,
            "search": Path(ctx.search_prompt_path or "").name,
            "single": Path(ctx.single_prompt_path or "").name,
        },
        "classifier": None,
        "tool_events": [],
        "usage": {"input_tokens": 0, "output_tokens": 0, "latency_ms": 0},
        "state_before": state.snapshot(),
    }

    def add_usage(usage: Usage) -> None:
        u = trace["usage"]
        u["input_tokens"] += usage.input_tokens
        u["output_tokens"] += usage.output_tokens
        u["latency_ms"] += usage.latency_ms

    def finish_reply(
        status: Any,
        *,
        reason: str | None = None,
        message: str | None = None,
        products: list[dict[str, int]] | None = None,
        options: list[dict[str, Any]] | None = None,
    ) -> AgentReply:
        msg = message or render_message(
            status,
            reason=reason,
            count=state.count,
            categories=categories_label,
        )
        reply = AgentReply(
            status=status,
            reason=reason,
            message=msg,
            category=state.category,
            applied=dict(state.applied),
            count=state.count,
            options=options if options is not None else [],
            products=products or [],
            state=state.snapshot(),
            trace_id=trace_id,
        )
        trace["status"] = status
        trace["reason"] = reason
        trace["state_after"] = state.snapshot()
        trace["total_latency_ms"] = int((time.perf_counter() - started) * 1000)
        try:
            write_trace(trace, traces_dir=ctx.traces_dir)
        except OSError:
            logger.exception("failed to write trace %s", trace_id)
        return reply

    gate = pre_agent_gate(text)
    if gate != "ok":
        state.phase = "classify"
        return finish_reply(gate)

    try:
        if ctx.config.mode == "single":
            return _run_single(text, state, ctx, cats, categories_label, trace, add_usage, finish_reply)
        return _run_dual(text, state, ctx, cats, categories_label, trace, add_usage, finish_reply)
    except StructuredParseError as exc:
        logger.info("structured parse exhausted: %s", exc)
        state.phase = "classify"
        return finish_reply("error")
    except Exception:
        logger.exception("agent turn failed trace_id=%s", trace_id)
        state.phase = "classify"
        return finish_reply("error")


def _run_dual(
    text: str,
    state: SessionState,
    ctx: AgentRuntime,
    cats: list[dict[str, Any]],
    categories_label: str,
    trace: dict[str, Any],
    add_usage: AddUsageFn,
    finish_reply: FinishReplyFn,
) -> AgentReply:
    refining = state.phase == "search" and bool(state.category)
    if refining:
        prior_category = state.category
        assert prior_category is not None
        # Classify first so a product-type switch clears the too_many budget
        # (clarify_used) instead of force-delivering under the old category.
        raw, _turn = _classify(text, ctx, cats, add_usage, prior_category=prior_category)
        result = _normalize_refine_classifier(raw, prior_category, ctx.tool_ctx.taxonomy)
        trace["classifier"] = result.model_dump()
        slug = result.category
        if result.disposition == "ok" and slug and slug != prior_category:
            _reset_for_reclassify(state)
            return _after_classifier(
                result,
                text,
                state,
                ctx,
                categories_label,
                trace,
                add_usage,
                finish_reply,
                prior_category=prior_category,
            )
        if result.disposition != "ok":
            return _after_classifier(
                result,
                text,
                state,
                ctx,
                categories_label,
                trace,
                add_usage,
                finish_reply,
                prior_category=prior_category,
            )
        finish = _run_search_loop(text, state, ctx, trace, add_usage)
        need_reclassify = state.applied == {} or not _trace_called(trace, SEARCH_WITH_FILTERS)
        if need_reclassify:
            _reset_for_reclassify(state)
            return _classify_then_search(
                text,
                state,
                ctx,
                cats,
                categories_label,
                trace,
                add_usage,
                finish_reply,
                prior_category=prior_category,
            )
        return _deliver(state, ctx, finish, finish_reply)
    return _classify_then_search(text, state, ctx, cats, categories_label, trace, add_usage, finish_reply)


def _classify_then_search(
    text: str,
    state: SessionState,
    ctx: AgentRuntime,
    cats: list[dict[str, Any]],
    categories_label: str,
    trace: dict[str, Any],
    add_usage: AddUsageFn,
    finish_reply: FinishReplyFn,
    *,
    prior_category: str | None = None,
) -> AgentReply:
    result, turn = _classify(text, ctx, cats, add_usage, prior_category=prior_category)
    del turn
    trace["classifier"] = result.model_dump()
    return _after_classifier(
        result,
        text,
        state,
        ctx,
        categories_label,
        trace,
        add_usage,
        finish_reply,
        prior_category=prior_category,
    )


def _classify(
    text: str,
    ctx: AgentRuntime,
    cats: list[dict[str, Any]],
    add_usage: AddUsageFn,
    *,
    prior_category: str | None = None,
) -> tuple[ClassifierResult, AssistantTurn]:
    template = _load_prompt(ctx.classify_prompt_path or Path())
    system = _fill(template, category_list=_categories_text(cats))
    if prior_category:
        user_content = (
            f"Follow-up after searching category `{prior_category}`. "
            "If this still selects catalog products or tightens filters, "
            "return disposition=ok with the best slug (same or switched). "
            f"User message:\n{text}"
        )
    else:
        user_content = text
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_content},
    ]
    parsed, turn = complete_structured(
        ctx.classify_client,
        messages,
        ClassifierResult,
        json_retries=ctx.config.json_retries,
    )
    add_usage(turn.usage)
    return parsed, turn


def _after_classifier(
    result: ClassifierResult,
    text: str,
    state: SessionState,
    ctx: AgentRuntime,
    categories_label: str,
    trace: dict[str, Any],
    add_usage: AddUsageFn,
    finish_reply: FinishReplyFn,
    *,
    prior_category: str | None = None,
) -> AgentReply:
    result = _normalize_refine_classifier(result, prior_category, ctx.tool_ctx.taxonomy)
    disposition = result.disposition
    slug = result.category

    if disposition == "ok":
        if not slug or ctx.tool_ctx.taxonomy.category(slug) is None:
            state.phase = "classify"
            state.category = None
            return finish_reply(
                "category_unsupported",
                message=render_message("category_unsupported", categories=categories_label),
            )
        state.category = slug
        state.phase = "search"
        state.applied = {}
        state.count = None
        state.ids = []
        state.options = []
        state.clarify_used = False
        finish = _run_search_loop(text, state, ctx, trace, add_usage)
        return _deliver(state, ctx, finish, finish_reply)

    state.phase = "classify"
    state.category = None
    return finish_reply(disposition, message=render_message(disposition, categories=categories_label))


def _with_current_filters(state: SessionState, text: str) -> str:
    """Refine in the same category: show the previous turn's `applied` before the new message."""
    if not state.applied:
        return text
    current = json.dumps(state.applied, ensure_ascii=False)
    return f"Current filters: {current}\nUser message:\n{text}"


def _run_search_loop(
    text: str,
    state: SessionState,
    ctx: AgentRuntime,
    trace: dict[str, Any],
    add_usage: AddUsageFn,
    *,
    client: LLMClient | None = None,
    prior_messages: list[dict[str, Any]] | None = None,
) -> FinishPayload | None:
    assert state.category is not None
    template = _load_prompt(ctx.search_prompt_path or Path())
    system = _fill(
        template,
        category=state.category,
        filter_schemas=_filter_summary(ctx.tool_ctx.taxonomy, state.category),
        user_text=text,
    )
    if prior_messages is None:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": _with_current_filters(state, text)},
        ]
    else:
        messages = [
            *prior_messages,
            {
                "role": "user",
                "content": (
                    f"Category locked to {state.category!r}. Continue search.\n"
                    + _with_current_filters(state, text)
                    if state.applied
                    else f"Category locked to {state.category!r}. Continue search for: {text}"
                ),
            },
        ]
    tools = [
        *tool_schemas(ctx.tool_ctx.taxonomy, state.category, max_ids=ctx.config.max_ids),
        FINISH_TOOL,
    ]
    return _tool_loop(messages, tools, state, ctx, trace, add_usage, client=client)


def _tool_loop(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    state: SessionState,
    ctx: AgentRuntime,
    trace: dict[str, Any],
    add_usage: AddUsageFn,
    *,
    client: LLMClient | None = None,
) -> FinishPayload | None:
    llm = client or ctx.search_client
    finish: FinishPayload | None = None
    for _step in range(ctx.config.step_cap):
        turn = llm.complete(messages, tools=tools)
        add_usage(turn.usage)
        messages.append(_assistant_message(turn))
        if not turn.tool_calls:
            if turn.content:
                try:
                    finish = FinishPayload.model_validate(_extract_json(turn.content))
                    break
                except (ValidationError, ValueError, json.JSONDecodeError):
                    messages.append(
                        {
                            "role": "user",
                            "content": "Call a tool or finish with the required JSON schema.",
                        }
                    )
                    continue
            break

        stop = False
        for tc in turn.tool_calls:
            event: dict[str, Any] = {"name": tc.name, "arguments": tc.arguments, "result": None}
            if tc.name == FINISH_TOOL_NAME:
                try:
                    finish = _parse_finish(tc.arguments)
                    event["result"] = finish.model_dump()
                    trace["tool_events"].append(event)
                    stop = True
                    break
                except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                    event["result"] = {"status": "invalid", "error": type(exc).__name__}
                    messages.append(_tool_result_msg(tc, event["result"]))
                    trace["tool_events"].append(event)
                    continue

            if tc.name == GET_PRODUCTS and not _allow_get_products(state, ctx.config):
                result = {
                    "status": "invalid",
                    "error": "get_products_forbidden",
                    "detail": (
                        "get_products forbidden: observation too_many=true or not within_limit. "
                        "Call finish with clarify (too_many/empty); get_products only when within_limit."
                    ),
                }
                event["result"] = result
                trace["tool_events"].append(event)
                messages.append(_tool_result_msg(tc, result))
                continue

            result = run_tool(tc.name, tc.arguments, ctx.tool_ctx)
            if tc.name == SEARCH_WITH_FILTERS:
                result = annotate_search_thresholds(result, ctx.config.max_results)
            event["result"] = _compact_tool_result(result)
            trace["tool_events"].append(event)
            _update_memory(state, tc.name, result)
            messages.append(_tool_result_msg(tc, result))
        if stop:
            break
    return finish


def _update_memory(state: SessionState, name: str, result: dict[str, Any]) -> None:
    status = result.get("status")
    if name == SEARCH_WITH_FILTERS and status in {"found", "empty"}:
        state.applied = dict(result.get("applied") or {})
        state.count = result.get("count")
        state.ids = []
    elif name == GET_OPTIONS and status in {"ok", "empty"}:
        state.options = list(result.get("options") or [])
        if result.get("applied") is not None:
            state.applied = dict(result.get("applied") or {})
        if result.get("count") is not None:
            state.count = result.get("count")
    elif name == GET_PRODUCTS and status in {"found", "not_found"}:
        state.ids = list(result.get("ids") or [])
        if result.get("applied") is not None:
            state.applied = dict(result.get("applied") or {})
        if result.get("count") is not None:
            state.count = result.get("count")


def _ensure_products(state: SessionState, ctx: AgentRuntime) -> None:
    if state.category is None or state.count is None or state.count <= 0:
        return
    if state.ids:
        return
    result = run_tool(
        GET_PRODUCTS,
        {
            "category": state.category,
            "filters": state.applied,
            "limit": ctx.config.max_ids,
        },
        ctx.tool_ctx,
    )
    if result.get("status") in {"found", "not_found"}:
        state.ids = list(result.get("ids") or [])


def _ensure_options(state: SessionState, ctx: AgentRuntime) -> None:
    if state.category is None or state.options:
        return
    result = run_tool(
        GET_OPTIONS,
        {"category": state.category, "filters": state.applied},
        ctx.tool_ctx,
    )
    if result.get("status") in {"ok", "empty"}:
        state.options = list(result.get("options") or [])


def _deliver(
    state: SessionState,
    ctx: AgentRuntime,
    finish: FinishPayload | None,
    finish_reply: FinishReplyFn,
) -> AgentReply:
    decision = decide_from_memory(state, ctx.config, finish)
    mark_clarify_used(state, decision)

    if decision.status == "clarify":
        opts: list[dict[str, Any]] = []
        if decision.reason == "too_many":
            _ensure_options(state, ctx)
            opts = options_for_reply(state)
        state.phase = "search"
        return finish_reply("clarify", reason=decision.reason, options=opts)

    _ensure_products(state, ctx)
    products = products_payload(state.ids, ctx.config.max_ids)
    state.phase = "classify"
    return finish_reply("results", products=products)


def _await_finish_classify(
    messages: list[dict[str, Any]],
    ctx: AgentRuntime,
    trace: dict[str, Any],
    add_usage: AddUsageFn,
    client: LLMClient,
) -> ClassifierResult | None:
    tools = [FINISH_CLASSIFY_TOOL]
    for _step in range(ctx.config.step_cap):
        turn = client.complete(messages, tools=tools, tool_choice="required")
        add_usage(turn.usage)
        messages.append(_assistant_message(turn))
        if not turn.tool_calls:
            if turn.content:
                try:
                    return ClassifierResult.model_validate(_extract_json(turn.content))
                except (ValidationError, ValueError, json.JSONDecodeError):
                    messages.append(
                        {
                            "role": "user",
                            "content": "Call finish_classify with the required JSON schema.",
                        }
                    )
                    continue
            return None
        for tc in turn.tool_calls:
            event: dict[str, Any] = {"name": tc.name, "arguments": tc.arguments, "result": None}
            if tc.name != FINISH_CLASSIFY_TOOL_NAME:
                event["result"] = {"status": "invalid", "error": "unexpected_tool"}
                messages.append(_tool_result_msg(tc, event["result"]))
                trace["tool_events"].append(event)
                continue
            try:
                clf = _parse_classifier_args(tc.arguments)
                event["result"] = clf.model_dump()
                trace["classifier"] = clf.model_dump()
                trace["tool_events"].append(event)
                messages.append(_tool_result_msg(tc, {"ok": True}))
                return clf
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                event["result"] = {"status": "invalid", "error": type(exc).__name__}
                messages.append(_tool_result_msg(tc, event["result"]))
                trace["tool_events"].append(event)
    return None


def _run_single(
    text: str,
    state: SessionState,
    ctx: AgentRuntime,
    cats: list[dict[str, Any]],
    categories_label: str,
    trace: dict[str, Any],
    add_usage: AddUsageFn,
    finish_reply: FinishReplyFn,
) -> AgentReply:
    client = ctx.single_client or ctx.search_client
    template = _load_prompt(ctx.single_prompt_path or ctx.classify_prompt_path or Path())
    system = _fill(template, category_list=_categories_text(cats), user_text=text)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": text},
    ]

    prior_category: str | None = None
    if state.phase == "search" and state.category:
        prior_category = state.category
        # Prefer finish_classify / structured classify before search so a
        # category switch resets clarify_used (same rule as dual mode).
        clf = _await_finish_classify(messages, ctx, trace, add_usage, client)
        if clf is None:
            raw, _turn = _classify(text, ctx, cats, add_usage, prior_category=prior_category)
            clf = raw
        clf = _normalize_refine_classifier(clf, prior_category, ctx.tool_ctx.taxonomy)
        trace["classifier"] = clf.model_dump()
        slug = clf.category
        if clf.disposition == "ok" and slug and slug != prior_category:
            _reset_for_reclassify(state)
            if ctx.tool_ctx.taxonomy.category(slug) is None:
                return finish_reply(
                    "category_unsupported",
                    message=render_message("category_unsupported", categories=categories_label),
                )
            state.category = slug
            state.phase = "search"
            state.applied = {}
            state.count = None
            state.ids = []
            state.options = []
            state.clarify_used = False
            finish = _run_search_loop(
                text, state, ctx, trace, add_usage, client=client, prior_messages=messages
            )
            return _deliver(state, ctx, finish, finish_reply)
        if clf.disposition != "ok":
            state.phase = "classify"
            state.category = None
            return finish_reply(
                clf.disposition,
                message=render_message(clf.disposition, categories=categories_label),
            )
        finish = _run_search_loop(
            text, state, ctx, trace, add_usage, client=client, prior_messages=messages
        )
        need_reclassify = state.applied == {} or not _trace_called(trace, SEARCH_WITH_FILTERS)
        if need_reclassify:
            _reset_for_reclassify(state)
        else:
            return _deliver(state, ctx, finish, finish_reply)

    clf = _await_finish_classify(messages, ctx, trace, add_usage, client)
    if clf is None:
        # Fall back to dual-style structured classify on the classify client.
        return _classify_then_search(
            text,
            state,
            ctx,
            cats,
            categories_label,
            trace,
            add_usage,
            finish_reply,
            prior_category=prior_category,
        )
    clf = _normalize_refine_classifier(clf, prior_category, ctx.tool_ctx.taxonomy)
    disposition = clf.disposition
    slug = clf.category
    if disposition != "ok":
        state.phase = "classify"
        state.category = None
        return finish_reply(
            disposition,
            message=render_message(disposition, categories=categories_label),
        )
    if not slug or ctx.tool_ctx.taxonomy.category(slug) is None:
        state.phase = "classify"
        return finish_reply(
            "category_unsupported",
            message=render_message("category_unsupported", categories=categories_label),
        )
    state.category = slug
    state.phase = "search"
    state.applied = {}
    state.count = None
    state.ids = []
    state.options = []
    state.clarify_used = False
    finish = _run_search_loop(
        text, state, ctx, trace, add_usage, client=client, prior_messages=messages
    )
    return _deliver(state, ctx, finish, finish_reply)


def build_runtime(
    tool_ctx: ToolContext,
    *,
    config: AgentConfig | None = None,
    classify_client: LLMClient | None = None,
    search_client: LLMClient | None = None,
    single_client: LLMClient | None = None,
    traces_dir: Path | str | None = None,
    use_env_clients: bool = False,
) -> AgentRuntime:
    """Собирает runtime; при `use_env_clients` создаёт клиентов из `config/llm` (нужны ключи)."""
    from llm.factory import create_client

    cfg = config or load_agent_config()
    if use_env_clients:
        classify_client = classify_client or create_client("classify")
        search_client = search_client or create_client("search")
        try:
            single_client = single_client or create_client("single")
        except (FileNotFoundError, ValueError):
            single_client = single_client or search_client
    if classify_client is None or search_client is None:
        raise ValueError("classify_client and search_client are required (or set use_env_clients=True)")
    return AgentRuntime(
        tool_ctx=tool_ctx,
        config=cfg,
        classify_client=classify_client,
        search_client=search_client,
        single_client=single_client,
        traces_dir=Path(traces_dir) if traces_dir is not None else DEFAULT_TRACES_DIR,
    )
