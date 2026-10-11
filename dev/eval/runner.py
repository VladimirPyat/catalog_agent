"""Прогон датасета через `handle_turn` с resume и append-only `turns.jsonl`."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent.config import AgentMode, load_agent_config
from agent.models import SessionState
from agent.orchestrator import build_runtime, handle_turn
from catalog.lookup import products_by_ids, skus_by_ids
from catalog.taxonomy import validate_filters
from core.settings import PROJECT_ROOT

from .dataset import (
    DatasetRow,
    build_tool_context,
    executor_matched_ids,
    group_cases,
    load_dataset,
    read_taxonomy_sha256,
)
from .providers import LabelPlayback, make_runtime_clients, model_slug, resolve_provider_model
from .score import score_turn


@dataclass
class RunStats:
    """Сводка одного запуска runner."""

    done: int = 0
    skipped: int = 0
    errors: int = 0
    stopped_early: bool = False


def results_dir(
    results_root: Path | str,
    provider: str,
    model: str,
    dataset_version: str,
    *,
    mode: str = "dual",
) -> Path:
    """`results/<provider>/<model_slug>/<mode>/<dataset_version>/`."""
    root = Path(results_root)
    if not root.is_absolute():
        root = PROJECT_ROOT / root
    return root / provider / model_slug(model) / mode / dataset_version

def load_turns_jsonl(path: Path) -> list[dict[str, Any]]:
    """Читает append-only turns.jsonl."""
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            records.append(json.loads(line))
    return records


def latest_attempts(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Последняя попытка по каждому case_id."""
    out: dict[str, dict[str, Any]] = {}
    for rec in records:
        case_id = str(rec.get("case_id", ""))
        if not case_id:
            continue
        prev = out.get(case_id)
        if prev is None or int(rec.get("attempt", 0)) >= int(prev.get("attempt", 0)):
            out[case_id] = rec
    return out


def is_case_done(record: dict[str, Any] | None) -> bool:
    """Кейс завершён, если последняя попытка без `run_error`."""
    if record is None:
        return False
    return record.get("run_error") in (None, "", False)


def next_attempt(records: list[dict[str, Any]], case_id: str) -> int:
    """Номер следующей попытки для case_id."""
    attempts = [int(r.get("attempt", 0)) for r in records if r.get("case_id") == case_id]
    return (max(attempts) + 1) if attempts else 1


def append_turn_record(path: Path, record: dict[str, Any]) -> None:
    """Дописать одну строку в turns.jsonl (никогда не перезаписывать файл целиком)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def load_trace_by_id(traces_dir: Path, trace_id: str) -> dict[str, Any] | None:
    """Найти запись трассировки по `trace_id` (последнее совпадение)."""
    if not traces_dir.is_dir():
        return None
    found: dict[str, Any] | None = None
    for path in sorted(traces_dir.glob("*.jsonl")):
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("trace_id") == trace_id:
                    found = rec
    return found


def _gp_called(tool_events: list[dict[str, Any]]) -> bool:
    for ev in tool_events:
        if ev.get("name") != "get_products":
            continue
        result = ev.get("result") or {}
        # Forbidden counts as called per contract.
        if result.get("error") == "get_products_forbidden" or result.get("status") is not None:
            return True
        return True
    return False


def _check_taxonomy(manifest_hash: str | None, taxonomy_sha_path: Path | str | None) -> None:
    current = read_taxonomy_sha256(taxonomy_sha_path) if taxonomy_sha_path else read_taxonomy_sha256()
    if manifest_hash and manifest_hash != current:
        raise RuntimeError(
            f"taxonomy hash mismatch: manifest={manifest_hash} current={current}; refuse to run"
        )


def run(
    *,
    provider: str,
    dataset_path: Path | str,
    results_root: Path | str,
    model: str | None = None,
    mode: AgentMode | None = None,
    dataset_version: str = "v1",
    database_url: str | None = None,
    max_consecutive_errors: int = 3,
    taxonomy_sha256: str | None = None,
    taxonomy_sha_path: Path | str | None = None,
    snapshot_id: str | None = None,
    fake: bool = False,
    score_after: bool = True,
    inter_case_delay: float = 0.0,
) -> RunStats:
    """Прогон кейсов с resume; при `fake=True` — LabelPlayback без сети.

    `mode` overrides `config/agent.yaml` (`dual` | `single`) for A/B runs; results
    land in separate folders so resume does not mix modes.
    `inter_case_delay` — пауза (сек) перед каждым не-skipped кейсом (free-tier / quota).
    """
    rows = load_dataset(dataset_path)
    cases = group_cases(rows)
    if provider == "fake" or fake:
        provider_name, model_name = "fake", model or "label_playback"
        playback = LabelPlayback()
        classify, search, single = playback.clients()
    else:
        provider_name, model_name = resolve_provider_model(provider, model)
        classify, search, single = make_runtime_clients(provider_name, model=model_name)
        playback = None

    _check_taxonomy(taxonomy_sha256, taxonomy_sha_path)

    agent_cfg = load_agent_config()
    if mode is not None:
        agent_cfg = agent_cfg.model_copy(update={"mode": mode})
    run_mode: AgentMode = agent_cfg.mode

    out_dir = results_dir(
        results_root, provider_name, model_name, dataset_version, mode=run_mode
    )
    turns_path = out_dir / "turns.jsonl"
    traces_dir = out_dir / "traces"
    traces_dir.mkdir(parents=True, exist_ok=True)

    existing = load_turns_jsonl(turns_path)
    latest = latest_attempts(existing)
    tool_ctx = build_tool_context(database_url=database_url)
    runtime = build_runtime(
        tool_ctx,
        config=agent_cfg,
        classify_client=classify,
        search_client=search,
        single_client=single,
        traces_dir=traces_dir,
    )

    stats = RunStats()
    consecutive_errors = 0
    snap = snapshot_id or ""

    for case_id, case_rows in cases.items():
        prev = latest.get(case_id)
        if is_case_done(prev):
            stats.skipped += 1
            continue

        if inter_case_delay > 0:
            time.sleep(inter_case_delay)

        attempt = next_attempt(existing, case_id)
        started = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        t0 = time.perf_counter()
        session: SessionState | None = None
        turn_payloads: list[dict[str, Any]] = []
        run_error: str | None = None
        tokens = {"input_tokens": 0, "output_tokens": 0}

        try:
            for row in case_rows:
                if playback is not None:
                    playback.set_row(row)
                reply = handle_turn(row.user_text, session, runtime)
                session = SessionState.model_validate(reply.state)
                trace = load_trace_by_id(traces_dir, reply.trace_id) or {}
                tool_events = list(trace.get("tool_events") or [])
                usage = trace.get("usage") or {}
                tokens["input_tokens"] += int(usage.get("input_tokens") or 0)
                tokens["output_tokens"] += int(usage.get("output_tokens") or 0)

                delivered_ids = [int(p["id"]) for p in reply.products if "id" in p]
                matched_ids: list[int] = []
                matched_skus: list[str] = []
                delivered_skus: list[str] = []
                product_lines: list[dict[str, Any]] = []

                if row.is_search() and reply.category and reply.applied is not None:
                    v = validate_filters(tool_ctx.taxonomy, reply.category, reply.applied)
                    applied: dict[str, Any] = dict(v.filters) if v.ok and v.filters is not None else dict(reply.applied)
                    matched_ids = executor_matched_ids(tool_ctx, reply.category, applied)
                    with tool_ctx.session_factory() as session_db:
                        if matched_ids:
                            matched_skus = skus_by_ids(session_db, matched_ids)
                        if delivered_ids:
                            delivered_skus = skus_by_ids(session_db, delivered_ids)
                            product_lines = products_by_ids(session_db, delivered_ids)

                if reply.status == "error":
                    run_error = f"agent status=error: {reply.message}"

                turn_payloads.append(
                    {
                        "turn": row.turn,
                        "user_text": row.user_text,
                        "reply": {
                            "status": reply.status,
                            "reason": reply.reason,
                            "message": reply.message,
                            "category": reply.category,
                            "applied": reply.applied,
                            "count": reply.count,
                        },
                        "classifier": trace.get("classifier"),
                        "tool_events": [
                            {
                                "name": ev.get("name"),
                                "arguments": ev.get("arguments"),
                                "result_status": (ev.get("result") or {}).get("status")
                                or (ev.get("result") or {}).get("error"),
                            }
                            for ev in tool_events
                        ],
                        "get_products_called": _gp_called(tool_events),
                        "delivered_ids": delivered_ids,
                        "delivered_skus": delivered_skus,
                        "matched_ids": matched_ids,
                        "matched_skus": matched_skus,
                        "product_lines": product_lines,
                        "error": None,
                        "trace_id": reply.trace_id,
                    }
                )
        except Exception as exc:  # noqa: BLE001 — provider / transport errors become run_error
            run_error = f"{type(exc).__name__}: {exc}"

        latency_ms = int((time.perf_counter() - t0) * 1000)
        record = {
            "case_id": case_id,
            "attempt": attempt,
            "started": started,
            "provider": provider_name,
            "model": model_name,
            "mode": run_mode,
            "snapshot_id": snap,
            "turns": turn_payloads,
            "run_error": run_error,
            "tokens": tokens,
            "latency_ms": latency_ms,
        }
        append_turn_record(turns_path, record)
        existing.append(record)
        latest[case_id] = record

        if run_error:
            stats.errors += 1
            consecutive_errors += 1
            if consecutive_errors >= max_consecutive_errors:
                stats.stopped_early = True
                break
        else:
            consecutive_errors = 0
            stats.done += 1

    if score_after and turns_path.is_file():
        from .report import write_reports

        write_reports(
            turns_path=turns_path,
            dataset_rows=rows,
            out_dir=out_dir,
            tax=tool_ctx.taxonomy,
            max_ids=agent_cfg.max_ids,
            provider=provider_name,
            model=model_name,
            mode=run_mode,
            dataset_version=dataset_version,
            snapshot_id=snap,
            taxonomy_sha256=taxonomy_sha256 or read_taxonomy_sha256(taxonomy_sha_path),
        )
    return stats


def score_only(
    *,
    turns_path: Path | str,
    dataset_path: Path | str,
    out_dir: Path | str | None = None,
    database_url: str | None = None,
    provider: str = "",
    model: str = "",
    mode: str = "",
    dataset_version: str = "v1",
    snapshot_id: str = "",
    taxonomy_sha256: str | None = None,
) -> Path:
    """Пересчитать machine/human/summary из turns.jsonl."""
    rows = load_dataset(dataset_path)
    tool_ctx = build_tool_context(database_url=database_url)
    agent_cfg = load_agent_config()
    path = Path(turns_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    destination = Path(out_dir) if out_dir is not None else path.parent
    if not destination.is_absolute():
        destination = PROJECT_ROOT / destination
    from .report import write_reports

    write_reports(
        turns_path=path,
        dataset_rows=rows,
        out_dir=destination,
        tax=tool_ctx.taxonomy,
        max_ids=agent_cfg.max_ids,
        provider=provider,
        model=model,
        mode=mode,
        dataset_version=dataset_version,
        snapshot_id=snapshot_id,
        taxonomy_sha256=taxonomy_sha256 or read_taxonomy_sha256(),
    )
    return destination


def score_case_record(
    case_rows: list[DatasetRow],
    record: dict[str, Any],
    *,
    tax: Any,
    max_ids: int,
) -> list[Any]:
    """Скоринг всех ходов одной попытки кейса."""
    by_turn = {int(t["turn"]): t for t in record.get("turns") or []}
    scores = []
    case_error = record.get("run_error")
    for row in case_rows:
        actual = by_turn.get(row.turn, {})
        payload = dict(actual)
        if case_error and not payload.get("error"):
            payload["run_error"] = case_error
        scores.append(score_turn(row, payload, tax=tax, max_ids=max_ids))
    return scores
