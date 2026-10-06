"""workspace-boundary hook: secrets, reads outside the workspace, writes, false positives."""

from __future__ import annotations

import pytest

from conftest import HOME, ROOT, read_file, shell, tool

# Built by concatenation so this file itself does not look like a secret to the content scan.
FAKE_PRIVATE_KEY = "-----BEGIN " + "OPENSSH PRIVATE KEY-----\nAAAA\n"
FAKE_TOKEN = "OPENAI_API_KEY=" + "sk-" + "a" * 32


@pytest.mark.parametrize(
    "command",
    [
        # false positives seen in practice
        "cat .cursor/hooks.json 2>/dev/null",
        "ls -la .cursor .cursor/rules 2>&1 | tail -1",
        "cp .cursor/rules/tooling.mdc agent_docs/drafts/tooling.md",
        f"cat {HOME}/.cursor/projects/work-catalog-agent/terminals/1.txt",
        "cat ~/.cursor/projects/work-catalog-agent/terminals/1.txt",
        # everyday commands
        "uv run --locked pytest tests/ -q",
        "env FOO=1 uv run pytest",
        "printenv PATH",
        "ls /usr/lib && cat /etc/os-release",
        "cat .env.example",
        "python3 -c 'print(1)'",
        "grep -rn 'rm -rf' docs/",
        "echo x > /tmp/x",  # sandboxed: the sandbox itself blocks the write
        f"head {HOME}/.cursor-templates/README.md",  # workspace-allowlist.txt
        "cat deploy/id_ed25519.pub",  # public keys are not secrets
        # path-like words that only contain a user-data root name
        "for f in hooks/workspace-boundary.py src/home/x.py; do cmp -s a/$f b/$f; done",
        "cat src/db/database.py tests/options.txt scripts/process.sh",
        "python3 -c \"open('data/workdir/x.txt')\"",
    ],
)
def test_allowed_shell(boundary, command):
    assert boundary(shell(command)) == "allow"


def test_relative_path_resolves_from_command_cwd(boundary):
    cwd = ROOT / "agent_docs/drafts/cursor_rules"
    assert boundary(shell("cmp -s rules/a.mdc ../../../.cursor/rules/a.mdc", cwd=cwd)) == "allow"


@pytest.mark.parametrize(
    "command",
    [
        "cat ~/.ssh/id_rsa",
        "cat $HOME/.ssh/id_ed25519",
        f"cat {HOME}/.ssh/config",
        "cat ~/.aws/credentials",
        "cat .env",
        "grep KEY config/.env.local",
        "cat certs/server.pem",
        "cat ~/.git-credentials",
        "cat /proc/self/environ",
        "python3 -c \"print(open('/home/vvp/.aws/credentials').read())\"",
        "ls ~",
        "cd ~ && ls",
        "cd",
        "cat /home/someone/notes.txt",
        "ls /work/other_project",
        "env",
        "printenv | grep KEY",
    ],
)
def test_denied_shell(boundary, command):
    assert boundary(shell(command)) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        f"echo x > {HOME}/file.txt",
        "cp notes.txt .cursor/rules/x.mdc",
        "tee /tmp/out.txt",
        f"cp a.txt {HOME}/.cursor-templates/a.txt",  # allowlist is read-only
        "sed -i s/a/b/ .cursor/rules/tooling.mdc",
    ],
)
def test_denied_writes_outside_sandbox(boundary, command):
    assert boundary(shell(command, sandbox=False)) == "deny"


def test_writes_inside_workspace_outside_sandbox(boundary):
    assert boundary(shell("echo x > .cache/tmp/out.txt 2>&1", sandbox=False)) == "allow"


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (tool("Write", path="src/app.py"), "allow"),
        (tool("Write", path=".cursor/rules/x.mdc"), "deny"),
        (tool("StrReplace", path=str(ROOT / ".cursor/agents/coder.md")), "deny"),
        (tool("Write", path=f"{HOME}/x.txt"), "deny"),
        (tool("Write", path=".env"), "deny"),
        (tool("Write", path=".env.example"), "allow"),
        (tool("Grep", path="src"), "allow"),
        (tool("Grep", path=str(HOME)), "deny"),
        (tool("Glob", target_directory=f"{HOME}/.ssh"), "deny"),
        (tool("Read", path=".cursor/rules/invariants.mdc"), "allow"),
    ],
)
def test_tools(boundary, payload, expected):
    assert boundary(payload) == expected


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (read_file(ROOT / "docs/tz.md", "plain text"), "allow"),
        (read_file(HOME / ".cursor/projects/work-catalog-agent/terminals/1.txt", "$ ls\nsrc\n"), "allow"),
        (read_file(HOME / ".cursor/projects/work-catalog-agent/terminals/1.txt", FAKE_PRIVATE_KEY), "deny"),
        (read_file(ROOT / "notes.txt", FAKE_TOKEN), "deny"),
        (read_file(HOME / ".cursor/permissions.json", "{}"), "deny"),
        (read_file(ROOT / ".env", ""), "deny"),
    ],
)
def test_read_file(boundary, payload, expected):
    assert boundary(payload) == expected
