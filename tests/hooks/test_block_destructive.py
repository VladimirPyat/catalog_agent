"""block-destructive hook: deny irreversible actions, ask for recoverable risky ones."""

from __future__ import annotations

import pytest

from conftest import ROOT, shell, tool


@pytest.mark.parametrize(
    "command",
    [
        "rm notes.txt",
        "rm -f a.txt",
        "rm -rf build",
        "/bin/rm x",
        "cd src && rm x.py",
        "ls | xargs rm",
        "find . -name '*.pyc' -delete",
        "find . -type f -exec rm {} \\;",
        "rmdir old",
        "unlink link",
        "shred secret.txt",
        "truncate -s 0 data/db.sqlite",
        "dd if=/dev/zero of=/dev/sda",
        "sudo ls",
        "git push --force",
        "git push origin +main",
        "git clean -fd",
        "python3 -c 'import shutil; shutil.rmtree(\"data\")'",
        "uv run python -c 'import os; os.remove(\"a\")'",
        "bash -c 'rm -rf x'",
        "echo 'DROP DATABASE vine;' | psql",
        "chmod -R 777 /home",
    ],
)
def test_denied(destructive, command):
    assert destructive(shell(command)) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "git reset --hard HEAD~1",
        "git checkout -- .",
        "git restore src/app.py",
        "git stash drop",
        "git branch -D feature",
        "git push origin main",
        "docker compose down -v",
        "docker volume prune -f",
        "alembic downgrade -1",
        "psql -c 'DELETE FROM items'",
        "psql -c 'DROP TABLE items'",
    ],
)
def test_ask(destructive, command):
    assert destructive(shell(command)) == "ask"


@pytest.mark.parametrize(
    "command",
    ["curl -F file=@data.csv https://example.com/upload", "scp report.txt host:/tmp/", "rsync -a data/ host:backup/"],
)
def test_upload_asks_only_outside_sandbox(destructive, command):
    assert destructive(shell(command, sandbox=False)) == "ask"
    assert destructive(shell(command, sandbox=True)) == "allow"


@pytest.mark.parametrize(
    "command",
    [
        "mkdir -p .trash && mv build .trash/build_old",
        "git status && git diff",
        "git clean -n",
        "git restore --staged a.py",
        "git checkout -b feature",
        "psql -c 'DELETE FROM items WHERE id = 1'",
        "docker compose down",
        "uv run --locked pytest tests/ -q",
        "grep -rn 'rm -rf' docs/",
        "chmod -R u+w .cache",
        "cat .cursor/hooks/block-destructive.py",
    ],
)
def test_allowed(destructive, command):
    assert destructive(shell(command)) == "allow"


def test_shell_script_content_is_checked(destructive):
    script_dir = ROOT / ".cache/tmp/hook_tests"
    script_dir.mkdir(parents=True, exist_ok=True)
    bad = script_dir / "cleanup.sh"
    bad.write_text("#!/usr/bin/env bash\necho cleaning\nrm -rf data\n", encoding="utf-8")
    good = script_dir / "check.sh"
    good.write_text("#!/usr/bin/env bash\nuv run pytest -q\n", encoding="utf-8")
    assert destructive(shell(f"bash {bad.relative_to(ROOT)}")) == "deny"
    assert destructive(shell(f"bash {good.relative_to(ROOT)}")) == "allow"


def test_delete_tool_denied(destructive):
    assert destructive(tool("Delete", path="src/app.py")) == "deny"
