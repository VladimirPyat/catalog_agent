#!/usr/bin/env python3
"""Shared helpers for project Cursor hooks.

Each hook reads one JSON payload from stdin and prints one JSON verdict:
{"permission": "allow" | "deny" | "ask", "user_message": ..., "agent_message": ...}.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
HOME = Path.home()

# Roots that hold user data or other projects; reading there needs an allowlist entry.
USER_DATA_ROOTS = tuple(
    Path(p) for p in ("/home", "/root", "/work", "/mnt", "/media", "/opt", "/srv", "/data", "/Users")
)

SAFE_ENV_NAMES = {".env.example", ".env.sample", ".env.template"}
SECRET_NAMES = {".netrc", ".git-credentials", ".pgpass", ".pypirc", ".npmrc", "credentials.json"}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"}
SECRET_DIRS = (
    HOME / ".ssh",
    HOME / ".aws",
    HOME / ".gnupg",
    HOME / ".kube",
    HOME / ".azure",
    HOME / ".config" / "gh",
    HOME / ".config" / "gcloud",
    HOME / ".docker" / "config.json",
)
SSH_KEY_NAME = re.compile(r"id_(?:rsa|dsa|ecdsa|ed25519)(?:_sk)?")
SERVICE_ACCOUNT_NAME = re.compile(r"service-account.*\.json")
PROC_ENVIRON = re.compile(r"/proc/[^/]+/environ")

# Secret-looking file content (checked by beforeReadFile, which receives the content).
SECRET_CONTENT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|\bsk-[A-Za-z0-9_-]{20,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{30,}"
    r"|\bgithub_pat_[A-Za-z0-9_]{30,}"
    r"|\bxox[abprs]-[A-Za-z0-9-]{10,}"
    r"|\bAIza[0-9A-Za-z_-]{35}"
)

# Paths embedded inside larger tokens, e.g. python -c "open('/home/u/.ssh/x')".
# Must start a path (not `src/home/...`) and end at a component boundary (not `/workspace`).
EMBEDDED_PATH = re.compile(
    r"(?<![\w.~/$-])"
    r"(?:(?:~|\$HOME|\$\{HOME\})|/(?:home|root|work|mnt|media|opt|srv|data|Users|proc))"
    r"(?=[/\s'\"`;|&<>(),]|$)"
    r"(?:/[^\s'\"`;|&<>(),]*)?"
)
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

WRAPPERS = {
    "sudo", "doas", "env", "command", "builtin", "exec", "nohup", "time", "nice", "ionice",
    "stdbuf", "timeout", "xargs", "watch", "then", "do", "else", "if", "while", "until", "!", "{",
}
WRAPPER_VALUE_OPTS = {
    "xargs": {"-I", "-L", "-n", "-P", "-d", "-E", "-s", "-a"},
    "env": {"-u", "-C", "-S"},
    "nice": {"-n"},
    "timeout": {"-s", "-k"},
    "sudo": {"-u", "-g"},
}
UV_RUN_VALUE_OPTS = {
    "--with", "--python", "-p", "--extra", "--group", "--env-file", "--directory", "--project", "--package",
}


def load_payload() -> dict:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {"_raw": raw}
    return data if isinstance(data, dict) else {}


def respond(permission: str, user_message: str = "", agent_message: str = "") -> None:
    out: dict[str, str] = {"permission": permission}
    if user_message:
        out["user_message"] = user_message
    if agent_message:
        out["agent_message"] = agent_message
    print(json.dumps(out))


def run(main) -> None:
    """Run a hook entrypoint; any crash denies (hooks.json uses failClosed too)."""
    try:
        main(load_payload())
    except Exception as exc:  # noqa: BLE001 - a broken hook must never allow by accident
        respond("deny", f"Project hook error: {exc}", "Project hook crashed; action denied for safety.")


# --- payload accessors ---------------------------------------------------------


def event_name(payload: dict) -> str:
    return str(payload.get("hook_event_name") or "")


def tool_name(payload: dict) -> str:
    name = str(payload.get("tool_name") or payload.get("toolName") or payload.get("tool") or "")
    return name.rsplit(":", 1)[-1].lower()


def tool_input(payload: dict) -> dict:
    inner = payload.get("tool_input") or payload.get("input") or payload.get("arguments") or {}
    return inner if isinstance(inner, dict) else {}


def shell_command(payload: dict) -> str:
    return str(payload.get("command") or tool_input(payload).get("command") or payload.get("_raw") or "")


def is_sandboxed(payload: dict) -> bool:
    return payload.get("sandbox") is True


def workspace_root(payload: dict) -> Path:
    cwd = payload.get("cwd")
    roots = [Path(r) for r in payload.get("workspace_roots") or [] if r]
    if roots:
        if cwd:
            for r in roots:
                if is_under(Path(cwd), r):
                    return r
        return roots[0]
    env_root = os.environ.get("CURSOR_PROJECT_DIR")
    if env_root:
        return Path(env_root)
    if HOOKS_DIR.parent.name == ".cursor":
        return HOOKS_DIR.parent.parent
    return Path.cwd()


def command_cwd(payload: dict, root: Path) -> Path:
    raw = payload.get("cwd") or tool_input(payload).get("working_directory")
    if not raw:
        return root
    p = Path(str(raw))
    return p if p.is_absolute() else root / p


# --- paths ------------------------------------------------------------------------


def is_under(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
    except ValueError:
        return False
    return True


def expand(raw: str, cwd: Path) -> Path:
    """Expand ~ / $HOME and make absolute against cwd, without following symlinks."""
    s = raw
    for prefix in ("${HOME}", "$HOME"):
        if s == prefix or s.startswith(prefix + "/"):
            s = str(HOME) + s[len(prefix):]
    s = os.path.expanduser(s)
    p = Path(s)
    if not p.is_absolute():
        p = cwd / p
    return Path(os.path.normpath(p))


def resolved(path: Path) -> Path:
    try:
        return path.resolve(strict=False)
    except (OSError, RuntimeError):
        return path


def is_secret_path(path: Path) -> bool:
    name = path.name
    if name.endswith(".pub"):
        return False
    if name == ".env" or (name.startswith(".env.") and name not in SAFE_ENV_NAMES):
        return True
    if name in SECRET_NAMES or path.suffix in SECRET_SUFFIXES:
        return True
    if SSH_KEY_NAME.fullmatch(name) or SERVICE_ACCOUNT_NAME.fullmatch(name):
        return True
    if PROC_ENVIRON.fullmatch(str(path)):
        return True
    return any(is_under(path, d) for d in SECRET_DIRS)


def project_slug(root: Path) -> str:
    """Folder name Cursor uses under ~/.cursor/projects/ (non-alphanumerics → '-')."""
    return re.sub(r"[^A-Za-z0-9]+", "-", str(root)).strip("-")


def read_allow_prefixes(root: Path) -> list[Path]:
    """Read-only locations outside the workspace: built-ins + workspace-allowlist.txt."""
    prefixes = [
        HOME / ".cursor" / "projects" / project_slug(root),  # terminals, transcripts of this project
        HOME / ".cursor" / "skills",
        HOME / ".cursor" / "skills-cursor",
        HOME / ".cursor" / "plugins" / "cache",
        HOME / ".local" / "share" / "uv",  # uv-managed Python interpreters
        HOME / ".local" / "bin",
    ]
    allowlist = HOOKS_DIR / "workspace-allowlist.txt"
    if allowlist.is_file():
        for line in allowlist.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                prefixes.append(Path(os.path.normpath(os.path.expanduser(line))))
    return prefixes


def read_problem(path: Path, root: Path) -> str | None:
    """Reason a read of `path` is not allowed, or None."""
    if is_secret_path(path) or is_secret_path(resolved(path)):
        return "secret"
    if is_under(path, root):
        return None
    if any(is_under(path, p) for p in read_allow_prefixes(root)):
        return None
    if any(is_under(path, r) for r in USER_DATA_ROOTS):
        return "outside"
    return None  # system paths: /usr, /etc, /tmp, ...


def write_problem(path: Path, root: Path) -> str | None:
    """Reason a write to `path` is not allowed, or None."""
    if str(path) in {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty"}:
        return None
    if is_secret_path(path):
        return "secret"
    if not is_under(path, root):
        return "outside"
    if is_under(path, root / ".cursor"):
        return "cursor"
    return None


# --- shell parsing ----------------------------------------------------------------


@dataclass
class Segment:
    """One simple command: argv plus its redirections."""

    argv: list[str] = field(default_factory=list)
    redirects: list[tuple[str, str]] = field(default_factory=list)


def tokenize(command: str) -> list[str]:
    lex = shlex.shlex(command, posix=True, punctuation_chars="();<>|&\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    try:
        return list(lex)
    except ValueError:
        return re.findall(r"[^\s;&|()<>]+|[;&|()<>\n]+", command)


def _is_redirect(tok: str) -> bool:
    return bool(tok) and all(c in "<>&|" for c in tok) and any(c in "<>" for c in tok)


def _is_separator(tok: str) -> bool:
    return bool(tok) and all(c in ";&|()\n" for c in tok)


def segments(command: str) -> list[Segment]:
    toks = tokenize(command)
    out: list[Segment] = []
    cur = Segment()
    i = 0
    while i < len(toks):
        tok = toks[i]
        if _is_redirect(tok):
            target = toks[i + 1] if i + 1 < len(toks) else ""
            cur.redirects.append((tok, target))
            i += 2
            continue
        if _is_separator(tok):
            if cur.argv or cur.redirects:
                out.append(cur)
            cur = Segment()
            i += 1
            continue
        cur.argv.append(tok.strip("`"))
        i += 1
    if cur.argv or cur.redirects:
        out.append(cur)
    return out


def base(tok: str) -> str:
    return tok.rsplit("/", 1)[-1]


def split_command(argv: list[str]) -> tuple[list[str], list[str]]:
    """Split leading assignments / wrappers (sudo, env, xargs, uv run, ...) from the real command."""
    prefix: list[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        name = base(tok)
        if ASSIGNMENT.match(tok):
            prefix.append(tok)
            i += 1
            continue
        if name in WRAPPERS:
            prefix.append(name)
            i += 1
            value_opts = WRAPPER_VALUE_OPTS.get(name, set())
            while i < len(argv) and argv[i].startswith("-"):
                i += 2 if argv[i] in value_opts else 1
            if name == "timeout" and i < len(argv):
                i += 1
            continue
        if name == "uv" and i + 1 < len(argv) and argv[i + 1] == "run":
            prefix += ["uv", "run"]
            i += 2
            while i < len(argv) and argv[i].startswith("-"):
                i += 2 if argv[i] in UV_RUN_VALUE_OPTS else 1
            continue
        break
    return prefix, argv[i:]


def path_candidates(argv: list[str]) -> list[str]:
    """Tokens that look like filesystem paths, plus paths embedded in code strings."""
    out: list[str] = []
    for tok in argv:
        out.extend(m.group(0) for m in EMBEDDED_PATH.finditer(tok))
        if "://" in tok:
            continue
        value = tok
        if tok.startswith("-"):
            if "=" not in tok:
                continue
            value = tok.split("=", 1)[1]
        elif ASSIGNMENT.match(tok):
            value = tok.split("=", 1)[1]
        if not value:
            continue
        if (
            value.startswith(("/", "~", "$HOME", "${HOME}", "./", "../"))
            or "/" in value
            or is_secret_path(Path(value))
        ):
            out.append(value)
    return out


def write_targets(seg: Segment) -> list[str]:
    targets = [t for op, t in seg.redirects if ">" in op and not op.endswith("&") and t and not t.isdigit()]
    _, words = split_command(seg.argv)
    if not words:
        return targets
    name = base(words[0])
    args = [a for a in words[1:] if not a.startswith("-")]
    if name in {"cp", "install", "ln", "rsync", "scp"} and args:
        targets.append(args[-1])
    elif name in {"mv", "touch", "mkdir", "tee", "truncate", "chmod", "chown"}:
        targets += args
    elif name in {"sed", "perl"} and any(a.startswith("-i") or a == "--in-place" for a in words[1:]):
        targets += args[1:]
    elif name == "dd":
        targets += [a[3:] for a in words[1:] if a.startswith("of=")]
    return targets
