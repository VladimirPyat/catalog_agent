"""Тонкий OpenAI-совместимый клиент и фабрика задач LLM."""

from llm.client import AssistantTurn, LLMClient, OpenAICompatibleClient, ToolCall, Usage
from llm.config import ProviderConfig, TaskConfig, load_providers, load_task_config
from llm.factory import create_client
from llm.fake import FakeLLMClient, ScriptedTurn
from llm.structured import StructuredParseError, complete_structured

__all__ = [
    "AssistantTurn",
    "FakeLLMClient",
    "LLMClient",
    "OpenAICompatibleClient",
    "ProviderConfig",
    "ScriptedTurn",
    "StructuredParseError",
    "TaskConfig",
    "ToolCall",
    "Usage",
    "complete_structured",
    "create_client",
    "load_providers",
    "load_task_config",
]
