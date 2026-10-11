"""Сборка LLM-клиентов для eval: провайдер из реестра, без правки task YAML."""

from __future__ import annotations

import json
import os
from typing import Any

from llm.client import LLMClient, OpenAICompatibleClient
from llm.config import PROVIDERS_PATH, TASKS_DIR, load_providers, load_task_config
from llm.fake import FakeLLMClient, ScriptedTurn

from .dataset import DatasetRow

EVAL_PROVIDERS = ("openai", "nvidia", "gemini")


def model_slug(model: str) -> str:
    """Имя модели для пути results/ (без `/`)."""
    return model.replace("/", "_").replace(" ", "_")


def resolve_provider_model(provider: str, model: str | None = None) -> tuple[str, str]:
    """`(provider, model)` с default_model из реестра."""
    providers = load_providers(PROVIDERS_PATH)
    if provider not in providers:
        raise ValueError(f"unknown provider {provider!r}; known={sorted(providers)}")
    resolved = model or providers[provider].default_model
    return provider, resolved


def make_client(
    provider: str,
    *,
    model: str | None = None,
    task: str = "search",
    api_key: str | None = None,
) -> OpenAICompatibleClient:
    """Клиент OpenAI-compatible для выбранного провайдера; ключ из env или аргумента."""
    providers = load_providers(PROVIDERS_PATH)
    if provider not in providers:
        raise ValueError(f"unknown provider {provider!r}")
    entry = providers[provider]
    task_cfg = load_task_config(task, tasks_dir=TASKS_DIR)
    key = (api_key if api_key is not None else os.environ.get(entry.api_key_env, "")).strip()
    if not key:
        raise ValueError(
            f"missing API key for provider {provider!r}: set environment variable {entry.api_key_env}"
        )
    _, resolved = resolve_provider_model(provider, model)
    return OpenAICompatibleClient(
        api_key=key,
        base_url=entry.base_url,
        model=resolved,
        temperature=task_cfg.temperature,
        retries=task_cfg.retries,
    )


def make_runtime_clients(
    provider: str,
    *,
    model: str | None = None,
) -> tuple[LLMClient, LLMClient, LLMClient]:
    """Тройка classify/search/single на одном провайдере и модели."""
    classify = make_client(provider, model=model, task="classify")
    search = make_client(provider, model=model, task="search")
    try:
        single = make_client(provider, model=model, task="single")
    except (FileNotFoundError, ValueError):
        single = search
    return classify, search, single


class LabelPlayback:
    """FakeLLM по меткам датасета: classify → search_with_filters → (get_products) → finish."""

    def __init__(self) -> None:
        self._row: DatasetRow | None = None
        self._search_step = 0

    def set_row(self, row: DatasetRow) -> None:
        """Установить ожидаемый ход перед `handle_turn`."""
        self._row = row
        self._search_step = 0

    def classify_client(self) -> FakeLLMClient:
        playback = self

        def responder(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> ScriptedTurn:
            _ = messages, tools
            row = playback._row
            if row is None:
                raise RuntimeError("LabelPlayback: row not set")
            disposition = row.exp_disposition or "out_of_scope"
            category = row.exp_category or None
            if not disposition and row.exp_status in {
                "out_of_scope",
                "category_unsupported",
                "multiclass_unsupported",
            }:
                disposition = row.exp_status
            payload = {"disposition": disposition or "out_of_scope", "category": category}
            return ScriptedTurn(content=json.dumps(payload, ensure_ascii=False))

        return FakeLLMClient(responder=responder)

    def search_client(self) -> FakeLLMClient:
        playback = self

        def responder(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> ScriptedTurn:
            _ = messages, tools
            row = playback._row
            if row is None:
                raise RuntimeError("LabelPlayback: row not set")
            step = playback._search_step
            playback._search_step += 1
            from llm.client import ToolCall

            if not row.is_search():
                # Should not reach search; finish empty clarify.
                finish_early = {
                    "reason": "goal_reached",
                    "outcome": "clarify",
                    "clarify_reason": "rephrase",
                }
                return ScriptedTurn(
                    tool_calls=[ToolCall(id="f0", name="finish", arguments=json.dumps(finish_early))]
                )

            if step == 0:
                search_args: dict[str, Any] = {
                    "category": row.exp_category,
                    "filters": row.exp_filters,
                }
                return ScriptedTurn(
                    tool_calls=[
                        ToolCall(
                            id="s0",
                            name="search_with_filters",
                            arguments=json.dumps(search_args, ensure_ascii=False),
                        )
                    ]
                )

            if row.exp_get_products == "yes" and step == 1:
                gp_args: dict[str, Any] = {
                    "category": row.exp_category,
                    "filters": row.exp_filters,
                }
                return ScriptedTurn(
                    tool_calls=[
                        ToolCall(
                            id="g0",
                            name="get_products",
                            arguments=json.dumps(gp_args, ensure_ascii=False),
                        )
                    ]
                )

            if row.exp_status == "results":
                finish = {"reason": "goal_reached", "outcome": "results"}
            else:
                finish = {
                    "reason": "goal_reached",
                    "outcome": "clarify",
                    "clarify_reason": row.exp_reason or "too_many",
                }
            return ScriptedTurn(
                tool_calls=[ToolCall(id="f0", name="finish", arguments=json.dumps(finish))]
            )

        return FakeLLMClient(responder=responder)

    def clients(self) -> tuple[LLMClient, LLMClient, LLMClient]:
        """classify / search / single (search)."""
        classify = self.classify_client()
        search = self.search_client()
        return classify, search, search


def secret_env_names() -> dict[str, str]:
    """provider → имя env-переменной с ключом."""
    providers = load_providers(PROVIDERS_PATH)
    return {name: providers[name].api_key_env for name in EVAL_PROVIDERS if name in providers}
