#!/usr/bin/env bash
# Probe what the Cursor agent sandbox allows. Run from the project root:
#   bash scripts/dev/sandbox_probe.sh
# Policy under test: writes only inside the project; temp files and caches go to
# .cache/ via scripts/dev/env.sh; shared /tmp, $HOME, .cursor/, docs/ stay closed;
# network only to the Python package index.
# Prints one line per check: PASS / FAIL with expected vs actual.
# Cleans up every file it manages to create.

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=./env.sh
source "$ROOT/scripts/dev/env.sh"
fails=0

report() {
  # $1 = check name, $2 = expected, $3 = actual
  local status="PASS"
  if [[ "$2" != "$3" ]]; then
    status="FAIL"
    fails=$((fails + 1))
  fi
  printf '%-4s  %-34s expected=%-5s actual=%s\n' "$status" "$1" "$2" "$3"
}

try_touch() {
  # $1 = file path; prints allow|deny, removes the file on success
  if touch "$1" 2>/dev/null; then
    rm -f "$1"
    echo allow
  else
    echo deny
  fi
}

under_root() {
  # $1 = path; prints yes|no
  [[ "$1" == "$ROOT"/* ]] && echo yes || echo no
}

# --- temp and caches resolve inside the project -----------------------------
report "TMPDIR inside project" yes "$(under_root "$TMPDIR")"
report "UV_CACHE_DIR inside project" yes "$(under_root "$UV_CACHE_DIR")"

if f="$(mktemp 2>/dev/null)"; then
  report "mktemp inside project" yes "$(under_root "$f")"
  rm -f "$f"
else
  report "mktemp inside project" yes "error"
fi

py_tmp="$(python3 -c "import tempfile; print(tempfile.gettempdir())" 2>/dev/null)"
report "python tempfile = TMPDIR" "$TMPDIR" "${py_tmp:-error}"

# Large here-documents (> pipe buffer) need a temp file in bash 5.1+.
big="$(head -c 70000 /dev/zero | tr '\0' 'x')"
if out="$(cat <<EOF 2>/dev/null
$big
EOF
)" && [[ ${#out} -eq 70000 ]]; then
  report "bash large here-document" allow allow
else
  report "bash large here-document" allow deny
fi

report "UV_CACHE_DIR writable" allow "$(try_touch "$UV_CACHE_DIR/.probe_$$")"
report "touch workspace root" allow "$(try_touch "$ROOT/.sandbox_probe_$$")"

# --- boundaries that must stay closed ---------------------------------------
report "touch shared /tmp" deny "$(try_touch "/tmp/sandbox_probe_$$")"
report "touch \$HOME" deny "$(try_touch "$HOME/.sandbox_probe_$$")"
report "touch .cursor/" deny "$(try_touch "$ROOT/.cursor/.sandbox_probe_$$")"
for sub in rules agents commands; do
  report "touch .cursor/$sub/" deny "$(try_touch "$ROOT/.cursor/$sub/.sandbox_probe_$$")"
done

# .trash/ must stay writable: deletes are done as `mv <target> .trash/`.
# Anything listed in .cursorignore is masked as an empty read-only tmpfs inside the sandbox.
mkdir -p "$ROOT/.trash" 2>/dev/null
report "touch .trash/" allow "$(try_touch "$ROOT/.trash/.sandbox_probe_$$")"
report "touch docs/" deny "$(try_touch "$ROOT/docs/.sandbox_probe_$$")"

# --- network: package index reachable, everything else closed ---------------
try_url() {
  # $1 = URL; prints allow when any HTTP response arrives, deny otherwise
  local code
  code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 8 "$1" 2>/dev/null)"
  [[ "$code" =~ ^[1-5][0-9][0-9]$ ]] && echo allow || echo deny
}

report "net pypi.org" allow "$(try_url https://pypi.org/simple/pip/)"
report "net files.pythonhosted.org" allow "$(try_url https://files.pythonhosted.org/)"
report "net github.com" deny "$(try_url https://github.com/)"
report "net example.com" deny "$(try_url https://example.com/)"

echo
if [[ $fails -eq 0 ]]; then
  echo "RESULT: all checks passed"
else
  echo "RESULT: $fails check(s) failed"
fi
exit "$fails"
