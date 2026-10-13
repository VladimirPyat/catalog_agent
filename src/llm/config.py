"""Конфиги провайдеров и задач LLM (`config/llm/`)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from core.settings import PROJECT_ROOT
from core.yaml_load import load_yaml

PROVIDERS_PATH = Path("config/llm/providers.yaml")
TASKS_DIR = Path("config/llm")
LLM_PROVIDER_ENV = "LLM_PROVIDER"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProviderConfig(_Model):
    """Один провайдер: endpoint, модель по умолчанию, имя переменной с ключом."""

    name: str
    base_url: str
    default_model: str
    api_key_env: str


class TaskConfig(_Model):
    """Задача LLM: провайдер, модель, температура, транспортные retry, путь к промпту."""

    name: str
    provider: str
    model: str | None = None
    temperature: float = 0.0
    retries: int = Field(default=3, ge=0)
    prompt: Path


def load_providers(path: Path | str = PROVIDERS_PATH) -> dict[str, ProviderConfig]:
    """Реестр провайдеров из `providers.yaml`."""
    raw = load_yaml(path)
    if not isinstance(raw, dict) or "providers" not in raw:
        raise ValueError(f"providers.yaml must have a 'providers' mapping: {path}")
    block = raw["providers"]
    if not isinstance(block, dict) or not block:
        raise ValueError("providers.yaml: 'providers' must be a non-empty mapping")
    out: dict[str, ProviderConfig] = {}
    for name, entry in block.items():
        if not isinstance(entry, dict):
            raise ValueError(f"provider {name!r} must be a mapping")
        out[str(name)] = ProviderConfig(name=str(name), **entry)
    return out


def provider_override() -> str | None:
    """Имя провайдера из env ``LLM_PROVIDER`` (без пробелов) или ``None``, если не задано."""
    value = os.environ.get(LLM_PROVIDER_ENV, "").strip()
    return value or None


def load_task_config(
    task: str,
    *,
    tasks_dir: Path | str = TASKS_DIR,
    providers_path: Path | str = PROVIDERS_PATH,
) -> TaskConfig:
    """Конфиг задачи `config/llm/<task>.yaml`.

    Env ``LLM_PROVIDER`` (если задан) заменяет провайдера задачи, модель —
    ``default_model`` этого провайдера; неизвестное имя → ``ValueError``.
    """
    directory = Path(tasks_dir)
    if not directory.is_absolute():
        directory = PROJECT_ROOT / directory
    path = directory / f"{task}.yaml"
    raw: Any = load_yaml(path)
    if not isinstance(raw, dict):
        raise ValueError(f"task config must be a mapping: {path}")
    prompt = Path(raw["prompt"])
    if not prompt.is_absolute():
        prompt = PROJECT_ROOT / prompt
    provider = str(raw["provider"])
    model = raw.get("model")
    override = provider_override()
    if override is not None:
        known = load_providers(providers_path)
        if override not in known:
            raise ValueError(
                f"{LLM_PROVIDER_ENV}={override!r} is not a known provider; "
                f"known: {', '.join(sorted(known))}"
            )
        provider = override
        model = None
    return TaskConfig(
        name=task,
        provider=provider,
        model=model,
        temperature=float(raw.get("temperature", 0.0)),
        retries=int(raw.get("retries", 3)),
        prompt=prompt,
    )


def resolve_model(task: TaskConfig, providers: dict[str, ProviderConfig]) -> str:
    """Модель задачи или default_model выбранного провайдера."""
    if task.provider not in providers:
        raise ValueError(f"unknown provider {task.provider!r} for task {task.name!r}")
    if task.model:
        return task.model
    return providers[task.provider].default_model


TaskName = Literal["classify", "search", "single"]
