"""Конфиг агента (`config/agent.yaml`)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.yaml_load import load_yaml

AGENT_CONFIG_PATH = Path("config/agent.yaml")

AgentMode = Literal["dual", "single"]


class AgentConfig(BaseModel):
    """Пороги и режим агента (без секретов)."""

    model_config = ConfigDict(extra="forbid")

    mode: AgentMode = "dual"
    max_results: int = Field(default=10, ge=1)
    max_ids: int = Field(default=20, ge=1)
    step_cap: int = Field(default=6, ge=1)
    json_retries: int = Field(default=2, ge=0)
    availability_order: list[str] = Field(
        default_factory=lambda: ["in_stock", "on_order", "out_of_stock"]
    )


def load_agent_config(path: Path | str = AGENT_CONFIG_PATH) -> AgentConfig:
    """Загружает и проверяет `config/agent.yaml`."""
    raw = load_yaml(path)
    if not isinstance(raw, dict):
        raise ValueError(f"agent config must be a mapping: {path}")
    return AgentConfig.model_validate(raw)
