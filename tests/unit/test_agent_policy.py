"""[S2-POL] finish + memory → public delivery decision."""

from __future__ import annotations

import pytest

from agent.config import AgentConfig
from agent.models import FinishPayload, SessionState
from agent.policy import decide_from_memory, mark_clarify_used, products_payload


@pytest.fixture
def cfg() -> AgentConfig:
    return AgentConfig(max_results=10, max_ids=20, step_cap=6, json_retries=2)


def test_empty_count_clarify(cfg: AgentConfig) -> None:
    """[S2-POL] count=0 → clarify/empty regardless of finish hint."""
    state = SessionState(category="gpu", count=0, applied={"price": {"$eq": 100}})
    finish = FinishPayload(reason="goal_reached", outcome="results", clarify_reason=None)
    d = decide_from_memory(state, cfg, finish)
    assert d.status == "clarify" and d.reason == "empty" and d.fetch_products is False


def test_too_many_first_clarify(cfg: AgentConfig) -> None:
    """[S2-POL] count > max_results and clarify_used=False → clarify/too_many."""
    state = SessionState(category="cpu", count=62, clarify_used=False)
    finish = FinishPayload(reason="goal_reached", outcome="clarify", clarify_reason="too_many")
    d = decide_from_memory(state, cfg, finish)
    assert d.status == "clarify" and d.reason == "too_many"
    mark_clarify_used(state, d)
    assert state.clarify_used is True


def test_too_many_second_delivers(cfg: AgentConfig) -> None:
    """[S2-POL] After one too_many clarify, still-wide search → results."""
    state = SessionState(category="cpu", count=40, clarify_used=True)
    finish = FinishPayload(reason="goal_reached", outcome="clarify", clarify_reason="too_many")
    d = decide_from_memory(state, cfg, finish)
    assert d.status == "results" and d.reason is None and d.fetch_products is True


def test_in_threshold_results(cfg: AgentConfig) -> None:
    """[S2-POL] 1…max_results → results."""
    state = SessionState(category="gpu", count=5, clarify_used=False)
    d = decide_from_memory(state, cfg, None)
    assert d.status == "results" and d.fetch_products is True


def test_boundary_max_results(cfg: AgentConfig) -> None:
    """[S2-POL] count == max_results → results; count == max_results+1 → clarify."""
    ok = SessionState(category="cpu", count=10)
    wide = SessionState(category="cpu", count=11)
    assert decide_from_memory(ok, cfg, None).status == "results"
    assert decide_from_memory(wide, cfg, None).status == "clarify"


def test_missing_count_rephrase_or_finish_reason(cfg: AgentConfig) -> None:
    """[S2-POL] count=None → clarify; prefer finish.clarify_reason when present."""
    state = SessionState(category="gpu", count=None)
    d = decide_from_memory(state, cfg, None)
    assert d.status == "clarify" and d.reason == "rephrase"
    finish = FinishPayload(reason="max_attempts", outcome="clarify", clarify_reason="empty")
    d2 = decide_from_memory(state, cfg, finish)
    assert d2.status == "clarify" and d2.reason == "empty"


def test_products_payload_truncates_and_shapes() -> None:
    """[S2-POL] Product refs are executor ids only, capped by max_ids."""
    assert products_payload([1, 2, 3], max_ids=2) == [{"id": 1}, {"id": 2}]
    assert products_payload([], max_ids=20) == []
