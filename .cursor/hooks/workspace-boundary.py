#!/usr/bin/env python3
"""Workspace boundary and secrets guard for Cursor hooks.

- Secrets (.env*, keys, ~/.ssh, ~/.aws, tokens, /proc/*/environ): never read or written.
- Reads outside the workspace: only system paths, built-in Cursor/uv locations,
  and prefixes from workspace-allowlist.txt (read-only).
- Writes: only inside the workspace and never under .cursor/. For sandboxed shell
  commands the Cursor sandbox already enforces writes, so only reads are checked.
- File content handed to beforeReadFile is scanned for secret-looking material.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True  # keep .cursor/hooks/ free of __pycache__

from pathlib import Path  # noqa: E402

from hooklib import (  # noqa: E402
    ASSIGNMENT,
    SECRET_CONTENT,
    base,
    command_cwd,
    event_name,
    expand,
    path_candidates,
    read_problem,
    respond,
    run,
    segments,
    shell_command,
    split_command,
    tool_input,
    tool_name,
    workspace_root,
    write_problem,
    write_targets,
)

WRITE_TOOLS = {"write", "strreplace", "delete", "editnotebook", "tabwrite", "tabdelete"}
PATH_KEYS = ("path", "file_path", "filePath", "target_directory", "target_notebook", "directory")

MESSAGES = {
    "secret": (
        "Blocked: {path} looks like a secret (keys, tokens, .env). Agents never read or write secrets.",
        "Secret path blocked by workspace-boundary hook. Use .env.example / placeholders; ask the user if a real value is needed.",
    ),
    "outside": (
        "Blocked: {path} is outside the workspace. Add a read-only prefix to .cursor/hooks/workspace-allowlist.txt if agents need it.",
        "Stay inside the project root (system paths are fine). Ask the user instead of escaping; do not retry with workarounds.",
    ),
    "cursor": (
        "Blocked write under .cursor/: {path}. Propose changes in agent_docs/drafts/cursor_rules/ — the user copies them.",
        "`.cursor/` is read-only for agents. Write a draft under agent_docs/drafts/cursor_rules/ mirroring the target path.",
    ),
    "env_dump": (
        "Blocked: dumping the whole environment can expose API keys. Use `printenv NAME` for a specific non-secret variable.",
        "Do not print the full environment; query specific non-secret variables only.",
    ),
    "content": (
        "Blocked: {path} contains secret-looking content (private key or API token).",
        "File content looks like a secret; do not read it. Ask the user for a redacted copy if needed.",
    ),
}


def deny(reason: str, path: Path | str = "") -> None:
    user, agent = MESSAGES[reason]
    respond("deny", user.format(path=path), agent)


def check_shell(payload: dict) -> None:
    root = workspace_root(payload)
    cwd = command_cwd(payload, root)
    sandboxed = payload.get("sandbox") is True
    for seg in segments(shell_command(payload)):
        plain = [base(t) for t in seg.argv if not ASSIGNMENT.match(t)]
        if plain in (["env"], ["printenv"], ["export", "-p"]):
            return deny("env_dump")
        reads = path_candidates(seg.argv) + [t for op, t in seg.redirects if op.startswith("<") and t]
        for raw in reads:
            path = expand(raw, cwd)
            problem = read_problem(path, root)
            if problem:
                return deny(problem, path)
        if not sandboxed:
            for raw in write_targets(seg):
                path = expand(raw, cwd)
                problem = write_problem(path, root)
                if problem:
                    return deny(problem, path)
        _, words = split_command(seg.argv)
        if words and words[0] == "cd":
            target = expand(words[1] if len(words) > 1 else "~", cwd)
            problem = read_problem(target, root)
            if problem:
                return deny(problem, target)
            cwd = target
    respond("allow")


def tool_paths(payload: dict) -> list[str]:
    inner = tool_input(payload)
    paths = [str(inner[k]) for k in PATH_KEYS if inner.get(k)]
    if isinstance(inner.get("paths"), list):
        paths += [str(p) for p in inner["paths"] if p]
    return paths


def check_tool(payload: dict) -> None:
    root = workspace_root(payload)
    cwd = command_cwd(payload, root)
    name = tool_name(payload)
    if name == "shell":
        return check_shell({**payload, "command": tool_input(payload).get("command", "")})
    for raw in tool_paths(payload):
        path = expand(raw.removeprefix("file://"), cwd)
        problem = write_problem(path, root) if name in WRITE_TOOLS else read_problem(path, root)
        if problem:
            return deny(problem, path)
    respond("allow")


def check_read_file(payload: dict) -> None:
    root = workspace_root(payload)
    raw = str(payload.get("file_path") or "").removeprefix("file://")
    if raw:
        path = expand(raw, root)
        problem = read_problem(path, root)
        if problem:
            return deny(problem, path)
        content = payload.get("content")
        if isinstance(content, str) and SECRET_CONTENT.search(content):
            return deny("content", path)
    respond("allow")


def main(payload: dict) -> None:
    event = event_name(payload)
    if event == "beforeShellExecution" or (not event and "command" in payload):
        return check_shell(payload)
    if event == "beforeReadFile" or (not event and "file_path" in payload and "tool_name" not in payload):
        return check_read_file(payload)
    return check_tool(payload)


if __name__ == "__main__":
    run(main)
