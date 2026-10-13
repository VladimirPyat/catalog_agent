"""Фабрика клиентов LLM по имени задачи."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from llm.client import LLMClient, OpenAICompatibleClient
from llm.config import (
    PROVIDERS_PATH,
    TASKS_DIR,
    load_providers,
    load_task_config,
    provider_override,
    resolve_model,
)

logger = logging.getLogger(__name__)


def _require_api_key(env_name: str, provider: str) -> str:
    value = os.environ.get(env_name, "").strip()
    if not value:
        raise ValueError(
            f"missing API key for provider {provider!r}: set environment variable {env_name}"
        )
    return value


def create_client(
    task: str,
    *,
    providers_path: Path | str = PROVIDERS_PATH,
    tasks_dir: Path | str = TASKS_DIR,
) -> LLMClient:
    """Создаёт OpenAI-compatible клиент для задачи; без ключа выбранного провайдера — ValueError.

    Провайдер — из YAML задачи или из env ``LLM_PROVIDER`` (одна строка INFO в лог).
    """
    providers = load_providers(providers_path)
    task_cfg = load_task_config(task, tasks_dir=tasks_dir, providers_path=providers_path)
    if task_cfg.provider not in providers:
        raise ValueError(f"unknown provider {task_cfg.provider!r} for task {task!r}")
    provider = providers[task_cfg.provider]
    api_key = _require_api_key(provider.api_key_env, provider.name)
    model = resolve_model(task_cfg, providers)
    logger.info(
        "llm task=%s provider=%s model=%s source=%s",
        task,
        provider.name,
        model,
        "env" if provider_override() is not None else "yaml",
    )
    return OpenAICompatibleClient(
        api_key=api_key,
        base_url=provider.base_url,
        model=model,
        temperature=task_cfg.temperature,
        retries=task_cfg.retries,
    )
