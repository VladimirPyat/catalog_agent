"""Проверка доступности провайдера LLM: ``python -m llm.probe <provider> [--timeout S]``.

Шаги: провайдер есть в ``config/llm/providers.yaml``; ключ задан; ``GET /models``
содержит ``default_model``; один короткий JSON-ответ модели. Код выхода:
``0`` — доступен, ``1`` — недоступен, ``2`` — ошибка использования
(неизвестный провайдер / аргументы). Одна строка в stderr; ключ и тела
ответов не печатаются.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence

from openai import OpenAI

from core.settings import load_provider_keys_from_dotenv
from llm.client import OpenAICompatibleClient
from llm.config import ProviderConfig, load_providers

EXIT_OK = 0
EXIT_UNAVAILABLE = 1
EXIT_USAGE = 2
DEFAULT_TIMEOUT_SECONDS = 20.0
PROBE_PROMPT = 'Reply with JSON only: {"ok": true}'


class ProbeFailure(Exception):
    """Провайдер не прошёл проверку; текст — короткая причина без секретов."""


def _model_listed(model: str, listed: Sequence[str]) -> bool:
    """``model`` есть в списке ``/models`` (с префиксом ``models/`` и без него)."""
    bare = model.removeprefix("models/")
    return any(item.removeprefix("models/") == bare for item in listed)


def _probe(provider: ProviderConfig, timeout: float) -> None:
    """Проверить провайдера; неуспех → ``ProbeFailure``, сбой SDK — исключение SDK."""
    api_key = os.environ.get(provider.api_key_env, "").strip()
    if not api_key:
        raise ProbeFailure(f"{provider.api_key_env} is not set")
    raw = OpenAI(
        api_key=api_key,
        base_url=provider.base_url,
        timeout=timeout,
        max_retries=0,
    )
    listed = [item.id for item in raw.models.list()]
    if not _model_listed(provider.default_model, listed):
        raise ProbeFailure("default_model not in /models")
    client = OpenAICompatibleClient(
        api_key=api_key,
        base_url=provider.base_url,
        model=provider.default_model,
        retries=0,
    )
    # OpenAICompatibleClient has no timeout parameter; reuse the bounded SDK client.
    client._client = raw
    turn = client.complete(
        [{"role": "user", "content": PROBE_PROMPT}],
        response_format={"type": "json_object"},
    )
    try:
        parsed = json.loads(turn.content or "")
    except json.JSONDecodeError as exc:
        raise ProbeFailure("reply is not JSON") from exc
    if not isinstance(parsed, dict):
        raise ProbeFailure("reply is not a JSON object")


def _report(provider: str, model: str, outcome: str) -> None:
    print(f"probe provider={provider} model={model} {outcome}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    """Точка входа CLI; возвращает код выхода 0 / 1 / 2."""
    parser = argparse.ArgumentParser(prog="python -m llm.probe", description=__doc__)
    parser.add_argument("provider", help="provider name from config/llm/providers.yaml")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="seconds per HTTP request (default: %(default)s)",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return EXIT_OK if exc.code == 0 else EXIT_USAGE
    if args.timeout <= 0:
        _report(args.provider, "-", "fail: --timeout must be > 0")
        return EXIT_USAGE

    model = "-"
    try:
        providers = load_providers()
        if args.provider not in providers:
            _report(
                args.provider,
                model,
                f"fail: unknown provider (known: {', '.join(sorted(providers))})",
            )
            return EXIT_USAGE
        provider = providers[args.provider]
        model = provider.default_model
        load_provider_keys_from_dotenv()
        _probe(provider, args.timeout)
    except ProbeFailure as exc:
        _report(args.provider, model, f"fail: {exc}")
        return EXIT_UNAVAILABLE
    except Exception as exc:
        _report(args.provider, model, f"fail: {type(exc).__name__}")
        return EXIT_UNAVAILABLE
    _report(args.provider, model, "ok")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
