"""[T4-U5] Resume: skip done cases, retry run_error, turns.jsonl append-only."""

from __future__ import annotations

import json
from pathlib import Path

from dev.eval.runner import (
    append_turn_record,
    is_case_done,
    latest_attempts,
    load_turns_jsonl,
    next_attempt,
)


def _rec(case_id: str, attempt: int, run_error: str | None) -> dict:
    return {
        "case_id": case_id,
        "attempt": attempt,
        "turns": [],
        "run_error": run_error,
    }


def test_t4_u5_done_skipped_error_retried_append_only(tmp_path: Path) -> None:
    """[T4-U5] done (run_error null) skipped; run_error retried; no overwrite of turns.jsonl."""
    path = tmp_path / "turns.jsonl"
    append_turn_record(path, _rec("e014", 1, "TimeoutError: boom"))
    append_turn_record(path, _rec("e031", 1, None))
    first_bytes = path.read_bytes()
    assert first_bytes.count(b"\n") == 2

    records = load_turns_jsonl(path)
    latest = latest_attempts(records)
    assert is_case_done(latest["e031"]) is True
    assert is_case_done(latest["e014"]) is False
    assert next_attempt(records, "e014") == 2
    assert next_attempt(records, "e031") == 2
    assert next_attempt(records, "e999") == 1

    # Simulate resume: retry only the failed case (append, never truncate).
    append_turn_record(path, _rec("e014", 2, None))
    after = path.read_bytes()
    assert after.startswith(first_bytes)
    assert after.count(b"\n") == 3

    records2 = load_turns_jsonl(path)
    latest2 = latest_attempts(records2)
    assert is_case_done(latest2["e014"]) is True
    assert is_case_done(latest2["e031"]) is True
    assert int(latest2["e014"]["attempt"]) == 2

    # Explicitly forbid rewrite semantics: opening with "w" is not used by helper.
    # Re-append keeps all historical attempts.
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    attempts_e014 = [r["attempt"] for r in lines if r["case_id"] == "e014"]
    assert attempts_e014 == [1, 2]
