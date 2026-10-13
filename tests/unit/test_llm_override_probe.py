"""[S31-llm-*] LLM_PROVIDER override and [S31-probe-*] `python -m llm.probe` (offline, SDK patched)."""

from __future__ import annotations

import logging
import subprocess  # nosec B404
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from llm import probe
from llm.client import AssistantTurn, OpenAICompatibleClient
from llm.config import load_providers, load_task_config, resolve_model
from llm.factory import create_client

ROOT = Path(__file__).resolve().parents[2]
TASKS = ("classify", "search", "single")
FAKE_KEY = "sk-test-SECRET-4f1c9e7d2b"  # recognisable fake, must never be printed


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never let a local .env leak real keys into these tests."""
    monkeypatch.setattr(probe, "load_provider_keys_from_dotenv", lambda **_k: None)
    monkeypatch.setattr("core.settings.load_provider_keys_from_dotenv", lambda **_k: None)


# --- override --------------------------------------------------------------


@pytest.mark.parametrize("task", TASKS)
def test_llm_env(task: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """[S31-llm-env] provider openai, model None → openai default_model; rest unchanged."""
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    base = load_task_config(task)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    cfg = load_task_config(task)
    providers = load_providers()
    assert cfg.provider == "openai"
    assert cfg.model is None
    assert resolve_model(cfg, providers) == providers["openai"].default_model
    assert cfg.temperature == base.temperature
    assert cfg.retries == base.retries
    assert cfg.prompt == base.prompt


@pytest.mark.parametrize("value", [None, "", "   "])
@pytest.mark.parametrize("task", TASKS)
def test_llm_unset(task: str, value: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    """[S31-llm-unset] unset / blank → YAML values (qwen, provider default model)."""
    if value is None:
        monkeypatch.delenv("LLM_PROVIDER", raising=False)
    else:
        monkeypatch.setenv("LLM_PROVIDER", value)
    cfg = load_task_config(task)
    assert cfg.provider == "qwen"
    assert cfg.model is None
    assert resolve_model(cfg, load_providers()) == "qwen-flash"


def test_llm_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """[S31-llm-unknown]"""
    monkeypatch.setenv("LLM_PROVIDER", "nope")
    with pytest.raises(ValueError) as exc:
        load_task_config("classify")
    text = str(exc.value)
    assert "LLM_PROVIDER" in text
    for name in ("openai", "qwen", "gemini", "nvidia"):
        assert name in text


def test_llm_unknown_via_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    """[S31-llm-unknown] the factory path (providers_path kwarg) fails the same way."""
    monkeypatch.setenv("LLM_PROVIDER", "nope")
    monkeypatch.setenv("QWEN_API_KEY", FAKE_KEY)
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        create_client("classify")


def test_llm_providers_path_kwarg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Coder deviation: `providers_path` validates the override against that registry."""
    reg = tmp_path / "providers.yaml"
    reg.write_text(
        "providers:\n"
        "  local:\n"
        "    base_url: http://127.0.0.1:9/v1\n"
        "    default_model: m-local\n"
        "    api_key_env: LOCAL_KEY\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_PROVIDER", "local")
    cfg = load_task_config("classify", providers_path=reg)
    assert cfg.provider == "local"
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        load_task_config("classify")  # default registry has no `local`


@pytest.mark.parametrize(("override", "source", "provider"), [("openai", "env", "openai"), (None, "yaml", "qwen")])
def test_llm_log(
    override: str | None,
    source: str,
    provider: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """[S31-llm-log] one INFO line with source=env|yaml; key never logged."""
    if override is None:
        monkeypatch.delenv("LLM_PROVIDER", raising=False)
    else:
        monkeypatch.setenv("LLM_PROVIDER", override)
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("QWEN_API_KEY", FAKE_KEY)
    caplog.set_level(logging.DEBUG)
    client = create_client("classify")
    assert isinstance(client, OpenAICompatibleClient)
    lines = [r for r in caplog.records if r.name == "llm.factory" and r.levelno == logging.INFO]
    assert len(lines) == 1
    msg = lines[0].getMessage()
    assert f"source={source}" in msg
    assert f"provider={provider}" in msg
    assert "task=classify" in msg
    for rec in caplog.records:
        assert FAKE_KEY not in rec.getMessage()
        assert FAKE_KEY not in str(rec.args)


# --- probe -----------------------------------------------------------------


class FakeSDK:
    """Stand-in for `openai.OpenAI` used by the probe (records constructor kwargs)."""

    instances: list[FakeSDK] = []
    listed: list[str] = []
    list_exc: Exception | None = None

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        FakeSDK.instances.append(self)
        self.models = SimpleNamespace(list=self._list)

    def _list(self) -> list[SimpleNamespace]:
        if FakeSDK.list_exc is not None:
            raise FakeSDK.list_exc
        return [SimpleNamespace(id=m) for m in FakeSDK.listed]


@pytest.fixture
def fake_sdk(monkeypatch: pytest.MonkeyPatch) -> type[FakeSDK]:
    FakeSDK.instances = []
    FakeSDK.listed = ["gpt-4o-mini", "gpt-4o"]
    FakeSDK.list_exc = None
    monkeypatch.setattr(probe, "OpenAI", FakeSDK)
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    return FakeSDK


def _patch_complete(monkeypatch: pytest.MonkeyPatch, behaviour: Any) -> list[Any]:
    seen_clients: list[Any] = []

    def _complete(self: OpenAICompatibleClient, messages: Any, **kwargs: Any) -> AssistantTurn:
        seen_clients.append(self._client)
        if isinstance(behaviour, Exception):
            raise behaviour
        return AssistantTurn(content=behaviour)

    monkeypatch.setattr(OpenAICompatibleClient, "complete", _complete)
    return seen_clients


def _assert_one_line_no_secret(out: str, err: str) -> str:
    assert FAKE_KEY not in out and FAKE_KEY not in err
    assert "Traceback" not in out + err
    lines = [ln for ln in err.splitlines() if ln.strip()]
    assert len(lines) == 1, err
    return lines[0]


def test_probe_ok(
    fake_sdk: type[FakeSDK], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """[S31-probe-ok] exit 0, one stderr line `ok`; bounded SDK client reused for complete."""
    seen = _patch_complete(monkeypatch, '{"ok": true}')
    assert probe.main(["openai"]) == 0
    out, err = capsys.readouterr()
    line = _assert_one_line_no_secret(out, err)
    assert line.endswith(" ok")
    assert "provider=openai" in line and "model=gpt-4o-mini" in line
    sdk = fake_sdk.instances[0]
    assert sdk.kwargs["max_retries"] == 0
    assert sdk.kwargs["timeout"] == probe.DEFAULT_TIMEOUT_SECONDS
    assert seen == [sdk]


def test_probe_timeout_arg(
    fake_sdk: type[FakeSDK], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _patch_complete(monkeypatch, '{"ok": true}')
    assert probe.main(["openai", "--timeout", "3.5"]) == 0
    assert fake_sdk.instances[0].kwargs["timeout"] == 3.5
    capsys.readouterr()
    assert probe.main(["openai", "--timeout", "0"]) == 2


def test_probe_models_prefix(
    fake_sdk: type[FakeSDK], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Gemini-style `models/<id>` listing counts as listed."""
    fake_sdk.listed = ["models/gpt-4o-mini"]
    _patch_complete(monkeypatch, '{"ok": true}')
    assert probe.main(["openai"]) == 0
    capsys.readouterr()


@pytest.mark.parametrize(
    "case", ["missing_key", "not_listed", "list_raises", "complete_raises", "non_json", "json_list"]
)
def test_probe_fail(
    case: str,
    fake_sdk: type[FakeSDK],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[S31-probe-fail] exit 1, one line, no traceback, key never printed."""
    behaviour: Any = '{"ok": true}'
    if case == "missing_key":
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    elif case == "not_listed":
        fake_sdk.listed = ["some-other-model"]
    elif case == "list_raises":
        fake_sdk.list_exc = RuntimeError(f"401 bad key {FAKE_KEY}")
    elif case == "complete_raises":
        behaviour = RuntimeError(f"boom {FAKE_KEY}")
    elif case == "non_json":
        behaviour = "sure, here you go"
    elif case == "json_list":
        behaviour = "[1, 2]"
    _patch_complete(monkeypatch, behaviour)
    assert probe.main(["openai"]) == 1
    out, err = capsys.readouterr()
    line = _assert_one_line_no_secret(out, err)
    assert "fail:" in line
    if case == "missing_key":
        assert "OPENAI_API_KEY is not set" in line
        assert fake_sdk.instances == []


def test_probe_usage(fake_sdk: type[FakeSDK], capsys: pytest.CaptureFixture[str]) -> None:
    """[S31-probe-usage] unknown provider / no args → 2."""
    assert probe.main(["nosuchprovider"]) == 2
    out, err = capsys.readouterr()
    line = _assert_one_line_no_secret(out, err)
    assert "unknown provider" in line and "openai" in line
    assert probe.main([]) == 2
    capsys.readouterr()
    assert fake_sdk.instances == []


def test_probe_cli_usage_subprocess() -> None:
    """[S31-probe-usage] real `python -m llm.probe` exit code 2 without traceback."""
    env = {"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"}
    proc = subprocess.run(  # nosec B603
        [sys.executable, "-m", "llm.probe", "nosuchprovider"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 2
    assert "Traceback" not in proc.stderr
    assert len([ln for ln in proc.stderr.splitlines() if ln.strip()]) == 1


def test_probe_imports() -> None:
    """[S31-probe-imports] runtime probe never imports tests/ or dev/."""
    text = (ROOT / "src" / "llm" / "probe.py").read_text(encoding="utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(("import ", "from ")):
            assert "tests" not in stripped
            assert not stripped.startswith(("from dev", "import dev"))
