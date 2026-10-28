"""Проба провайдеров: список моделей + крошечный tool-call smoke."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from openai import OpenAI

from llm.config import PROVIDERS_PATH, load_providers

from .providers import EVAL_PROVIDERS, resolve_provider_model

# Colab defaults + local qwen for model listing / smoke.
ALL_PROBE_PROVIDERS = (*EVAL_PROVIDERS, "qwen")


@dataclass
class ProbeResult:
    """Строка таблицы пробы."""

    provider: str
    model: str
    models_ok: bool
    tool_call_ok: bool
    error: str = ""
    models_count: int = 0
    default_present: bool = False


@dataclass
class ModelListResult:
    """Результат `GET /models` для одного провайдера (без печати ключей)."""

    provider: str
    api_key_env: str
    base_url: str
    default_model: str
    key_present: bool
    models_ok: bool
    model_ids: list[str] = field(default_factory=list)
    error: str = ""


def _client(provider: str) -> tuple[OpenAI, str, str]:
    providers = load_providers(PROVIDERS_PATH)
    entry = providers[provider]
    key = os.environ.get(entry.api_key_env, "").strip()
    if not key:
        raise ValueError(f"missing {entry.api_key_env}")
    _, model = resolve_provider_model(provider, None)
    return OpenAI(api_key=key, base_url=entry.base_url), model, entry.api_key_env


def list_models(provider: str) -> ModelListResult:
    """Запросить доступные model id у провайдера (ключ из env, значение не логируется)."""
    providers = load_providers(PROVIDERS_PATH)
    if provider not in providers:
        return ModelListResult(
            provider=provider,
            api_key_env="",
            base_url="",
            default_model="",
            key_present=False,
            models_ok=False,
            error=f"unknown provider {provider!r}; known={sorted(providers)}",
        )
    entry = providers[provider]
    key_present = bool(os.environ.get(entry.api_key_env, "").strip())
    result = ModelListResult(
        provider=provider,
        api_key_env=entry.api_key_env,
        base_url=entry.base_url,
        default_model=entry.default_model,
        key_present=key_present,
        models_ok=False,
    )
    if not key_present:
        result.error = f"missing {entry.api_key_env}"
        return result
    try:
        client, _default, _env = _client(provider)
        listed = client.models.list()
        ids = sorted({m.id for m in listed.data})
        result.model_ids = ids
        result.models_ok = True
    except Exception as exc:  # noqa: BLE001 — listing must not crash the CLI
        result.error = f"{type(exc).__name__}: {exc}"
    return result


def list_models_many(providers: list[str] | None = None) -> list[ModelListResult]:
    """Список моделей для нескольких провайдеров."""
    names = providers if providers is not None else list(ALL_PROBE_PROVIDERS)
    return [list_models(name) for name in names]


def format_model_lists(
    results: list[ModelListResult],
    *,
    substrings: list[str] | None = None,
) -> str:
    """Печать списков моделей; опционально фильтр по подстрокам id (без учёта регистра)."""
    needles = [s.lower() for s in (substrings or []) if s.strip()]
    blocks: list[str] = []
    for r in results:
        head = (
            f"## {r.provider}  key={r.api_key_env} present={r.key_present}  "
            f"default={r.default_model!r}  base_url={r.base_url}"
        )
        blocks.append(head)
        if r.error:
            blocks.append(f"ERROR: {r.error}")
            blocks.append("")
            continue
        ids = r.model_ids
        if needles:
            ids = [mid for mid in ids if any(n in mid.lower() for n in needles)]
            blocks.append(f"filter={needles!r} matched={len(ids)} / total={len(r.model_ids)}")
        else:
            blocks.append(f"count={len(ids)}")
        for mid in ids:
            mark = "  (default)" if mid == r.default_model else ""
            blocks.append(f"  {mid}{mark}")
        if r.default_model and r.default_model not in r.model_ids:
            blocks.append(f"  note: default {r.default_model!r} not in /models list")
        blocks.append("")
    return "\n".join(blocks).rstrip() + "\n"

def _bare_model_id(model_id: str) -> str:
    # Gemini's OpenAI-compatible /models returns ids as "models/<name>"; chat expects "<name>".
    return model_id.removeprefix("models/")


def pick_model(available_ids: list[str], candidates: list[str]) -> str | None:
    """Первый кандидат, присутствующий в `/models` (сравнение без префикса `models/`)."""
    bare = {_bare_model_id(mid) for mid in available_ids}
    for cand in candidates:
        if _bare_model_id(cand) in bare:
            return _bare_model_id(cand)
    return None


def pick_models_by_tier(
    available_ids: list[str],
    tiers: dict[str, list[str]],
) -> dict[str, str | None]:
    """`{tier: model|None}` по спискам кандидатов (например `big` / `small`)."""
    return {tier: pick_model(available_ids, cands) for tier, cands in tiers.items()}


def probe_provider(provider: str, *, model: str | None = None) -> ProbeResult:
    """Один провайдер: /models + минимальный chat с tool."""
    try:
        client, default_model, _env = _client(provider)
    except ValueError as exc:
        return ProbeResult(
            provider=provider,
            model=model or "",
            models_ok=False,
            tool_call_ok=False,
            error=str(exc),
        )
    resolved = model or default_model
    result = ProbeResult(provider=provider, model=resolved, models_ok=False, tool_call_ok=False)
    try:
        listed = client.models.list()
        ids = [m.id for m in listed.data]
        result.models_count = len(ids)
        result.default_present = resolved in ids or any(resolved in i for i in ids)
        result.models_ok = result.models_count > 0
    except Exception as exc:  # noqa: BLE001 — probe must not crash the notebook
        result.error = f"models: {type(exc).__name__}: {exc}"
        return result

    tools: list[dict[str, Any]] = [
        {
            "type": "function",
            "function": {
                "name": "ping",
                "description": "Return ok",
                "parameters": {
                    "type": "object",
                    "properties": {"x": {"type": "string"}},
                    "required": ["x"],
                },
            },
        }
    ]
    try:
        # OpenAI SDK tool schemas are TypedDict-heavy; probe uses a minimal dict payload.
        kwargs: dict[str, Any] = {
            "model": resolved,
            "messages": [{"role": "user", "content": "Call ping with x=hi"}],
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0,
            # Reasoning models (gpt-oss, nemotron) spend tokens on thinking before the call.
            "max_tokens": 512,
        }
        response = client.chat.completions.create(**kwargs)
        msg = response.choices[0].message
        result.tool_call_ok = bool(getattr(msg, "tool_calls", None))
        if not result.tool_call_ok:
            result.error = "no tool_calls" + (" (text reply only)" if msg.content else "")
    except Exception as exc:  # noqa: BLE001
        result.error = f"tool_call: {type(exc).__name__}: {exc}"
    return result


def probe_many(providers: list[str] | None = None) -> list[ProbeResult]:
    """Проба списка провайдеров (по умолчанию openai/nvidia/gemini)."""
    names = providers if providers is not None else list(EVAL_PROVIDERS)
    return [probe_provider(name) for name in names]


def format_probe_table(results: list[ProbeResult]) -> str:
    """Текстовая таблица для печати в notebook."""
    header = f"{'provider':<10} {'model':<40} {'models_ok':<10} {'tool_ok':<8} {'n':<5} error"
    lines = [header, "-" * len(header)]
    for r in results:
        lines.append(
            f"{r.provider:<10} {r.model:<40} {str(r.models_ok):<10} {str(r.tool_call_ok):<8} "
            f"{r.models_count:<5} {r.error}"
        )
    return "\n".join(lines)
