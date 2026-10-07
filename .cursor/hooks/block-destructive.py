#!/usr/bin/env python3
"""Destructive-action guard for Cursor hooks.

deny — irreversible: any rm / rmdir / unlink / shred, find -delete, sudo, mkfs, dd to a
       device, truncate, git push --force, git clean, recursive chmod/chown outside the
       project, Python file-deletion APIs in inline code, DROP DATABASE/SCHEMA, the Delete tool.
ask  — recoverable but risky: git reset --hard / checkout -- / restore / stash drop /
       branch -D / push, docker volume removal, alembic downgrade, DROP TABLE / TRUNCATE /
       DELETE without WHERE, and (outside the sandbox) sending files over the network.
Shell scripts from the workspace (`bash x.sh`, `./x.sh`) are checked by content too.
"""

from __future__ import annotations

import re
import sys

sys.dont_write_bytecode = True  # keep .cursor/hooks/ free of __pycache__

from pathlib import Path  # noqa: E402

from hooklib import (  # noqa: E402
    base,
    command_cwd,
    event_name,
    expand,
    is_sandboxed,
    is_under,
    respond,
    run,
    segments,
    shell_command,
    split_command,
    tool_name,
    workspace_root,
)

TRASH_HINT = "Move instead: mkdir -p .trash && mv <target> .trash/ (the user empties .trash/)."
AGENT_DENY = "Blocked by project hook block-destructive. Do not retry with workarounds; use .trash/ or ask the user."

DELETE_COMMANDS = {"rm", "rmdir", "unlink", "shred", "wipefs", "srm"}
SHELLS = {"bash", "sh", "zsh", "dash"}
PY_DELETE = re.compile(r"shutil\.rmtree|os\.(?:remove|unlink|rmdir|removedirs)\b|\.(?:unlink|rmdir)\(|send2trash")
SQL_DROP_HARD = re.compile(r"\bDROP\s+(?:DATABASE|SCHEMA)\b", re.I)
SQL_DROP_TABLE = re.compile(r"\bDROP\s+TABLE\b|\bTRUNCATE\s+(?:TABLE\s+)?[A-Za-z_\"]", re.I)
SQL_DELETE = re.compile(r"\bDELETE\s+FROM\b", re.I)
SQL_WHERE = re.compile(r"\bWHERE\b", re.I)
MAX_SCRIPT_BYTES = 256_000

Verdict = tuple[str, str] | None  # (permission, reason)


def worst(a: Verdict, b: Verdict) -> Verdict:
    rank = {None: 0, "ask": 1, "deny": 2}
    return a if rank[a[0] if a else None] >= rank[b[0] if b else None] else b


def git_verdict(args: list[str]) -> Verdict:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in {"-C", "-c"} else 1
    if i >= len(args):
        return None
    sub, rest = args[i], args[i + 1:]
    if sub == "push":
        if any(a.startswith("--force") or a in {"-f", "--mirror", "--delete", "-d"} or (a.startswith("+") and len(a) > 1) for a in rest):
            return ("deny", "git push --force / --delete rewrites remote history")
        return ("ask", "git push sends code to a remote; commits are pushed only on user request")
    if sub == "clean":
        dry = any(a in {"-n", "--dry-run"} or (a.startswith("-") and not a.startswith("--") and "n" in a) for a in rest)
        return None if dry else ("deny", "git clean permanently deletes untracked files")
    if sub == "reset" and any(a in {"--hard", "--merge", "--keep"} for a in rest):
        return ("ask", "git reset --hard discards uncommitted work")
    if sub == "checkout" and any(a in {"--", ".", "-f", "--force"} for a in rest):
        return ("ask", "git checkout -- / . discards uncommitted changes")
    if sub == "restore" and not ("--staged" in rest and not ({"--worktree", "-W"} & set(rest))):
        return ("ask", "git restore discards uncommitted changes in the working tree")
    if sub == "stash" and rest[:1] and rest[0] in {"drop", "clear"}:
        return ("ask", "git stash drop/clear deletes stashed work")
    if sub == "branch" and ("-D" in rest or ({"-d", "--delete"} & set(rest) and {"-f", "--force"} & set(rest))):
        return ("ask", "git branch -D deletes a branch with unmerged commits")
    if sub in {"filter-branch", "filter-repo"} or (sub == "reflog" and "expire" in rest) or (sub == "gc" and any(a.startswith("--prune") for a in rest)):
        return ("ask", f"git {sub} rewrites or prunes history")
    return None


def docker_verdict(words: list[str]) -> Verdict:
    args = words[1:]
    if base(words[0]) == "docker-compose" or args[:1] == ["compose"]:
        if "down" in args and ({"-v", "--volumes", "--rmi"} & set(args)):
            return ("ask", "docker compose down -v deletes database volumes")
        return None
    if args[:1] == ["volume"] and args[1:2] and args[1] in {"rm", "prune"}:
        return ("ask", "docker volume rm/prune deletes stored data")
    if "prune" in args:
        return ("ask", "docker prune deletes containers / images / volumes")
    if args[:1] == ["run"] and "--privileged" in args:
        return ("ask", "privileged container has full host access")
    return None


def network_verdict(name: str, args: list[str]) -> Verdict:
    if name == "curl":
        data_opts = {"-d", "--data", "--data-binary", "--data-raw", "--data-urlencode", "--json"}
        for i, a in enumerate(args):
            nxt = args[i + 1] if i + 1 < len(args) else ""
            if a in {"-F", "--form", "-T", "--upload-file"} or a.startswith(("-F", "-T")):
                return ("ask", "curl uploads local data")
            if a in data_opts and nxt.startswith("@"):
                return ("ask", "curl sends a local file")
    if name == "wget" and any(a.startswith(("--post-file", "--body-file")) for a in args):
        return ("ask", "wget sends a local file")
    if name in {"scp", "sftp", "ftp", "nc", "ncat", "netcat", "ssh"}:
        return ("ask", f"{name} can send local data to another host")
    if name == "rsync" and any(":" in a and not a.startswith(("/", ".", "-")) for a in args):
        return ("ask", "rsync to a remote host")
    return None


def script_path(name: str, words: list[str], cwd: Path, root: Path) -> Path | None:
    candidate = ""
    if name in SHELLS | {"source", "."}:
        if "-c" in words:
            return None
        candidate = next((a for a in words[1:] if not a.startswith("-")), "")
    elif words[0].endswith(".sh") or words[0].startswith(("./", "/")):
        candidate = words[0]
    if not candidate:
        return None
    path = expand(candidate, cwd)
    if is_under(path, root) and path.is_file() and path.stat().st_size <= MAX_SCRIPT_BYTES:
        return path
    return None


def check_command(command: str, cwd: Path, root: Path, sandboxed: bool, depth: int = 0) -> Verdict:
    verdict: Verdict = None
    for seg in segments(command):
        prefix, words = split_command(seg.argv)
        if {"sudo", "doas"} & set(prefix):
            return ("deny", "sudo/doas is never run by agents")
        if not words:
            continue
        name, args = base(words[0]), words[1:]
        if name in SHELLS and "-c" in args and args.index("-c") + 1 < len(args):
            verdict = worst(verdict, check_command(args[args.index("-c") + 1], cwd, root, sandboxed, depth))
        elif name == "eval":
            verdict = worst(verdict, check_command(" ".join(args), cwd, root, sandboxed, depth))
        elif name in DELETE_COMMANDS or name.startswith("mkfs"):
            return ("deny", f"{name} deletes permanently. {TRASH_HINT}")
        elif name == "truncate":
            return ("deny", "truncate destroys file content")
        elif name == "dd" and any(a.startswith("of=/dev/") for a in args):
            return ("deny", "dd to a device overwrites a disk")
        elif name == "find" and (
            "-delete" in args
            or any(a in {"-exec", "-execdir", "-ok", "-okdir"} and i + 1 < len(args) and base(args[i + 1]) in DELETE_COMMANDS for i, a in enumerate(args))
        ):
            return ("deny", f"find deletes files. {TRASH_HINT}")
        elif name in {"chmod", "chown", "chgrp"} and ({"-R", "--recursive"} & set(args)):
            targets = [expand(a, cwd) for a in args if not a.startswith("-")][1:]
            if any(not is_under(t, root) for t in targets):
                return ("deny", f"recursive {name} outside the project")
        elif name == "git":
            verdict = worst(verdict, git_verdict(args))
        elif name in {"docker", "docker-compose"}:
            verdict = worst(verdict, docker_verdict(words))
        elif name == "alembic" and "downgrade" in args:
            verdict = worst(verdict, ("ask", "alembic downgrade drops schema objects and data"))
        elif not sandboxed:
            verdict = worst(verdict, network_verdict(name, args))
        if depth == 0:
            script = script_path(name, words, cwd, root)
            if script is not None:
                inner = check_command(script.read_text(encoding="utf-8", errors="replace"), cwd, root, sandboxed, depth + 1)
                if inner:
                    verdict = worst(verdict, (inner[0], f"script {script.name}: {inner[1]}"))
        if words[0] == "cd" and len(words) > 1:
            cwd = expand(words[1], cwd)
        if verdict and verdict[0] == "deny":
            return verdict
    if PY_DELETE.search(command):
        return ("deny", f"inline code deletes files. {TRASH_HINT}")
    if SQL_DROP_HARD.search(command):
        return ("deny", "DROP DATABASE/SCHEMA")
    if SQL_DROP_TABLE.search(command):
        verdict = worst(verdict, ("ask", "DROP TABLE / TRUNCATE deletes table data"))
    if any(SQL_DELETE.search(s) and not SQL_WHERE.search(s) for s in command.split(";")):
        verdict = worst(verdict, ("ask", "DELETE without WHERE wipes a whole table"))
    return verdict


def main(payload: dict) -> None:
    name = tool_name(payload)
    if name in {"delete", "tabdelete"}:
        return respond("deny", f"Delete tool is disabled. {TRASH_HINT}", AGENT_DENY)
    if event_name(payload) not in {"", "beforeShellExecution"} and name != "shell":
        return respond("allow")
    root = workspace_root(payload)
    verdict = check_command(shell_command(payload), command_cwd(payload, root), root, is_sandboxed(payload))
    if verdict is None:
        return respond("allow")
    permission, reason = verdict
    if permission == "deny":
        return respond("deny", f"Blocked: {reason}", AGENT_DENY)
    respond("ask", f"Needs your approval: {reason}.", f"Project hook asks the user: {reason}.")


if __name__ == "__main__":
    run(main)
