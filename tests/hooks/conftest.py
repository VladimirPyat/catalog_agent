"""Run Cursor hook scripts as subprocesses with Cursor-like JSON payloads.

By default the installed hooks in .cursor/hooks/ are tested; set
HOOKS_DIR=agent_docs/drafts/cursor_rules/hooks to test drafts before installing.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOKS_DIR = Path(os.environ.get("HOOKS_DIR", ROOT / ".cursor/hooks"))
if not HOOKS_DIR.is_absolute():
    HOOKS_DIR = ROOT / HOOKS_DIR
HOME = Path.home()


def run_hook(script: str, payload: dict) -> dict:
    payload = {"workspace_roots": [str(ROOT)], **payload}
    proc = subprocess.run(
        [sys.executable, str(HOOKS_DIR / script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def shell(command: str, *, sandbox: bool = True, cwd: Path = ROOT) -> dict:
    return {"hook_event_name": "beforeShellExecution", "command": command, "cwd": str(cwd), "sandbox": sandbox}


def read_file(path: Path | str, content: str = "") -> dict:
    return {"hook_event_name": "beforeReadFile", "file_path": str(path), "content": content}


def tool(name: str, **tool_input: object) -> dict:
    return {"hook_event_name": "preToolUse", "tool_name": name, "tool_input": tool_input, "cwd": str(ROOT)}


@pytest.fixture
def boundary():
    return lambda payload: run_hook("workspace-boundary.py", payload)["permission"]


@pytest.fixture
def destructive():
    return lambda payload: run_hook("block-destructive.py", payload)["permission"]
