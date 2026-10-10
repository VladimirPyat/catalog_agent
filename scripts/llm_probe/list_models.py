"""Список моделей провайдера (OpenAI-compatible `/models`) и простой JSON-вызов на одной из них.

Запуск из корня проекта (нужна сеть):
    PYTHONPATH=src:. uv run --locked python scripts/llm_probe/list_models.py <provider> [model_id]

Провайдеры — из `config/llm/providers.yaml`. Ключ берётся из окружения / `.env` и никогда не печатается.
"""

from __future__ import annotations

import os
import sys

import tests.live.conftest  # noqa: F401  # loads known provider keys from .env without printing
from openai import OpenAI

from llm.client import OpenAICompatibleClient
from llm.config import load_providers


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    name = sys.argv[1]
    provider = load_providers()[name]
    key = os.environ.get(provider.api_key_env, "").strip()
    if not key:
        print(f"{provider.api_key_env} is not set")
        return 1

    ids = sorted(m.id.removeprefix("models/") for m in OpenAI(api_key=key, base_url=provider.base_url).models.list())
    print(f"provider: {name}; configured default_model: {provider.default_model}")
    print(f"{len(ids)} models available:")
    for model_id in ids:
        print(f"  {model_id}")

    model = sys.argv[2] if len(sys.argv) > 2 else provider.default_model
    print(f"\nsmoke test on: {model}")
    client = OpenAICompatibleClient(api_key=key, base_url=provider.base_url, model=model, temperature=0.0, retries=1)
    turn = client.complete(
        [{"role": "user", "content": 'Reply with JSON only: {"ok": true, "category": "gpu"} for the query "видюха 5070"'}],
        response_format={"type": "json_object"},
    )
    print(f"reply: {turn.content}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
