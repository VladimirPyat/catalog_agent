"""[S2-CFG] Agent and LLM task config load."""

from __future__ import annotations

from pathlib import Path

from agent.config import load_agent_config
from llm.config import load_providers, load_task_config, resolve_model


def test_load_agent_yaml() -> None:
    """[S2-CFG] config/agent.yaml: dual mode and frozen thresholds."""
    cfg = load_agent_config()
    assert cfg.mode == "dual"
    assert cfg.max_results == 10
    assert cfg.max_ids == 20
    assert cfg.step_cap == 6
    assert cfg.json_retries == 2
    assert cfg.availability_order == ["in_stock", "on_order", "out_of_stock"]


def test_load_llm_tasks_and_providers() -> None:
    """[S2-CFG] providers registry + classify/search/single tasks resolve prompts."""
    providers = load_providers()
    assert "openai" in providers
    assert providers["openai"].api_key_env == "OPENAI_API_KEY"
    for task in ("classify", "search", "single"):
        tc = load_task_config(task)
        assert tc.provider in providers
        assert tc.prompt.is_file(), f"missing prompt for {task}: {tc.prompt}"
        model = resolve_model(tc, providers)
        assert isinstance(model, str) and model


def test_agent_config_path_exists() -> None:
    """[S2-CFG] Tracked config files exist under config/."""
    assert Path("config/agent.yaml").is_file()
    for name in ("providers", "classify", "search", "single"):
        assert Path(f"config/llm/{name}.yaml").is_file()
