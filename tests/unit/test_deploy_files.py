"""[S31-d-*] Static checks of deploy files (no Docker, no network)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = ROOT / "Dockerfile"
COMPOSE = ROOT / "compose.yaml"
CADDYFILE = ROOT / "Caddyfile"
DOCKERIGNORE = ROOT / ".dockerignore"
ENTRYPOINT = ROOT / "scripts" / "deploy" / "entrypoint.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "deploy.yml"
ENV_EXAMPLE = ROOT / ".env.example"
DEPLOY_SECRETS = ("DEPLOY_HOST", "DEPLOY_USER", "DEPLOY_SSH_KEY", "DEPLOY_KNOWN_HOSTS", "DEPLOY_PATH")


def _compose() -> dict[str, Any]:
    data = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _stages(text: str) -> list[list[str]]:
    """Dockerfile split into stages (lines after each FROM, comments stripped, continuations joined)."""
    joined = re.sub(r"\\\n", " ", text)
    stages: list[list[str]] = []
    for raw in joined.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.upper().startswith("FROM "):
            stages.append([line])
        elif stages:
            stages[-1].append(line)
    return stages


def test_d_compose() -> None:
    """[S31-d-compose]"""
    data = _compose()
    app = data["services"]["app"]
    caddy = data["services"]["caddy"]
    assert "ports" not in app
    env_file = app["env_file"]
    assert env_file == ".env" or env_file == [".env"]
    assert app["environment"]["WEB_CONFIG_PATH"] == "config/web.prod.yaml"
    assert "traces:/app/data/traces" in app["volumes"]
    assert "traces" in data["volumes"]
    for svc in (app, caddy):
        assert svc["logging"]["driver"] == "json-file"
        assert svc["logging"]["options"]["max-size"]
        assert svc["logging"]["options"]["max-file"]
    ports = caddy["ports"]
    assert any(p.endswith(":80") for p in ports)
    assert any(p.endswith(":443") for p in ports)
    assert "${HTTP_PORT:-80}:80" in ports
    assert "${HTTPS_PORT:-443}:443" in ports
    assert "./Caddyfile:/etc/caddy/Caddyfile:ro" in caddy["volumes"]
    assert caddy["depends_on"]["app"]["condition"] == "service_healthy"


def test_d_docker() -> None:
    """[S31-d-docker]"""
    text = DOCKERFILE.read_text(encoding="utf-8")
    stages = _stages(text)
    app_stages = [s for s in stages if "ghcr.io/astral-sh/uv" not in s[0]]
    assert len(app_stages) == 2, [s[0] for s in stages]
    builder, runtime = app_stages
    assert " AS builder" in builder[0] and " AS runtime" in runtime[0]
    b = "\n".join(builder)
    r = "\n".join(runtime)
    assert re.search(r"uv sync --locked --no-dev\b", b)
    assert "alembic upgrade head" in b
    assert "dev.catalog_build import" in b
    assert "COPY data/catalog_ready/" in b
    user = [ln for ln in runtime if ln.upper().startswith("USER ")]
    assert user and user[-1].split()[1] not in ("root", "0")
    assert any(ln.upper().startswith("HEALTHCHECK ") for ln in runtime)
    assert "/health" in r
    entry = [ln for ln in runtime if ln.upper().startswith("ENTRYPOINT ")]
    assert entry and "scripts/deploy/entrypoint.sh" in entry[-1]
    copies = [ln for ln in runtime if ln.upper().startswith("COPY ")]
    for ln in copies:
        assert " dev/" not in ln and "tests/" not in ln and "docs/" not in ln, ln
        assert ".env" not in ln, ln
    assert any("--from=builder /app/data/db/catalog.db" in ln for ln in copies)
    assert "PYTHONPATH=/app/src" in r
    assert "WEB_CONFIG_PATH=config/web.prod.yaml" in r


def test_d_entry() -> None:
    """[S31-d-entry]"""
    bash = shutil.which("bash")
    assert bash
    proc = subprocess.run(  # nosec B603
        [bash, "-n", str(ENTRYPOINT)], capture_output=True, text=True, timeout=30, check=False
    )
    assert proc.returncode == 0, proc.stderr
    assert os.access(ENTRYPOINT, os.X_OK)
    text = ENTRYPOINT.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in text
    for needle in ("--workers 1", "--proxy-headers", "exec uvicorn", "llm.probe", "LLM_PREFER_PROVIDER"):
        assert needle in text, needle
    assert 'export LLM_PROVIDER="$LLM_PREFER_PROVIDER"' in text


def _run_entrypoint(tmp_path: Path, prefer: str | None, probe_rc: int) -> tuple[int, str, str]:
    """Run the entrypoint with stub `python` / `uvicorn` on PATH; returns (rc, stderr, LLM_PROVIDER seen)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "python").write_text(f"#!/bin/sh\nexit {probe_rc}\n", encoding="utf-8")
    (bin_dir / "uvicorn").write_text(
        '#!/bin/sh\nprintf "%s" "${LLM_PROVIDER-<unset>}" > "$OUT_FILE"\n', encoding="utf-8"
    )
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    out_file = tmp_path / "seen.txt"
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "OUT_FILE": str(out_file)}
    if prefer is not None:
        env["LLM_PREFER_PROVIDER"] = prefer
    bash = shutil.which("bash")
    assert bash
    proc = subprocess.run(  # nosec B603
        [bash, str(ENTRYPOINT)], env=env, capture_output=True, text=True, timeout=30, check=False
    )
    return proc.returncode, proc.stderr, out_file.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("prefer", "probe_rc", "expected", "log"),
    [
        ("openai", 0, "openai", "entrypoint: using provider openai"),
        ("openai", 1, "<unset>", "unavailable, staying on config default"),
        ("", 0, "<unset>", None),
        (None, 0, "<unset>", None),
    ],
)
def test_d_entry_behaviour(
    tmp_path: Path, prefer: str | None, probe_rc: int, expected: str, log: str | None
) -> None:
    """Extra: probe ok → LLM_PROVIDER exported; fail or empty → config default."""
    rc, err, seen = _run_entrypoint(tmp_path, prefer, probe_rc)
    assert rc == 0, err
    assert seen == expected
    if log is not None:
        assert log in err
    else:
        assert "entrypoint:" not in err


def _ignore_patterns() -> set[str]:
    out: set[str] = set()
    for raw in DOCKERIGNORE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            out.add(line.rstrip("/"))
    return out


def test_d_ignore() -> None:
    """[S31-d-ignore]"""
    pats = _ignore_patterns()
    for must in (".env", ".git", "tests", "docs", "agent_docs", "data/db", "data/traces", "dev/colab_eval"):
        assert must in pats, must
    keep_all = (
        "src", "config", "dev", "data/catalog_ready", "uv.lock", "pyproject.toml",
        "alembic", "scripts", "scripts/deploy",
    )
    for keep in keep_all:
        assert keep not in pats, keep
    assert not any(p.startswith("!") for p in pats)
    for p in pats:
        assert not (p.endswith(".csv") or p in ("data", "data/*", "*.lock")), p


def test_d_workflow() -> None:
    """[S31-d-workflow]"""
    text = WORKFLOW.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    # PyYAML (YAML 1.1) reads the bare key `on` as True.
    trigger = data.get("on", data.get(True))
    if isinstance(trigger, dict):
        assert set(trigger) == {"workflow_dispatch"}
    else:
        assert trigger == "workflow_dispatch"
    assert data["permissions"] == {"contents": "read"}
    uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", text, flags=re.MULTILINE)
    assert all(u.startswith("actions/") for u in uses), uses
    for name in DEPLOY_SECRETS:
        assert f"secrets.{name}" in text, name
    assert "git pull --ff-only" in text
    assert "docker compose up -d --build" in text
    assert "StrictHostKeyChecking=yes" in text
    assert "<<'REMOTE'" in text
    remote = text.split("<<'REMOTE'", 1)[1]
    assert "${{" not in remote.split("REMOTE", 1)[0]


def test_d_workflow_scripts_parse(tmp_path: Path) -> None:
    """Extra: every `run:` block of deploy.yml is valid bash (heredoc terminator survives YAML)."""
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = data["jobs"]["deploy"]["steps"]
    runs = [s["run"] for s in steps if "run" in s]
    assert len(runs) == 2
    bash = shutil.which("bash")
    assert bash
    for i, body in enumerate(runs):
        script = tmp_path / f"step{i}.sh"
        script.write_text(body, encoding="utf-8")
        proc = subprocess.run(  # nosec B603
            [bash, "-n", str(script)], capture_output=True, text=True, timeout=30, check=False
        )
        assert proc.returncode == 0, proc.stderr
        assert "warning" not in proc.stderr.lower(), proc.stderr
    deploy = runs[1]
    assert "\nREMOTE\n" in deploy or deploy.rstrip().endswith("\nREMOTE")
    remote = deploy.split("<<'REMOTE'\n", 1)[1].rsplit("REMOTE", 1)[0]
    script = tmp_path / "remote.sh"
    script.write_text(remote, encoding="utf-8")
    proc = subprocess.run(  # nosec B603
        [bash, "-n", str(script)], capture_output=True, text=True, timeout=30, check=False
    )
    assert proc.returncode == 0, proc.stderr
    assert 'cd "$1"' in remote


def test_d_secrets() -> None:
    """[S31-d-secrets]"""
    key_assign = re.compile(r"[A-Z_]*_API_KEY\s*[=:]\s*\S")
    for path in (DOCKERFILE, COMPOSE, CADDYFILE, WORKFLOW, ENTRYPOINT):
        text = path.read_text(encoding="utf-8")
        assert "sk-" not in text, path
        assert not key_assign.search(text), path


def test_d_envexample() -> None:
    """[S31-d-envexample] final .env.example + compose provider default without colon."""
    lines = [ln.rstrip() for ln in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()]
    assert "SITE_ADDRESS=" in lines
    for name in ("QUOTA_IP_SALT", "LLM_PREFER_PROVIDER", "WEB_CONFIG_PATH", "HTTP_PORT", "HTTPS_PORT"):
        commented = [ln for ln in lines if re.match(rf"#\s*{name}=", ln)]
        active = [ln for ln in lines if ln.startswith(f"{name}=")]
        assert commented, name
        assert not active, name
    for name in ("OPENAI_API_KEY", "QWEN_API_KEY"):
        assert f"{name}=" in lines
    env = _compose()["services"]["app"]["environment"]
    assert env["LLM_PREFER_PROVIDER"] == "${LLM_PREFER_PROVIDER-openai}"
    assert "QUOTA_IP_SALT" not in env


def test_d_caddyfile() -> None:
    """Extra: Caddy proxies to app:8080 with an :80 fallback site address."""
    text = CADDYFILE.read_text(encoding="utf-8")
    assert "{$SITE_ADDRESS::80}" in text
    assert "reverse_proxy app:8080" in text
    caddy_env = _compose()["services"]["caddy"]["environment"]
    assert caddy_env["SITE_ADDRESS"] == "${SITE_ADDRESS:-:80}"
