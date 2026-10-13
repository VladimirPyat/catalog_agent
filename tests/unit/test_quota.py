"""[S31-q-unit-*] DailyRequestQuota: limit, off switch, MSK day boundary, HMAC keys, threads."""

from __future__ import annotations

import re
import threading
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from api.quota import DailyRequestQuota

MSK = ZoneInfo("Europe/Moscow")


class Clock:
    """Mutable aware-datetime holder used as the quota clock."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def make_quota(limit: int, clock: Clock, *, salt: str = "test-salt") -> DailyRequestQuota:
    return DailyRequestQuota(limit=limit, salt=salt, timezone="Europe/Moscow", clock=clock)


def test_q_unit_limit() -> None:
    """[S31-q-unit-limit]"""
    q = make_quota(2, Clock(datetime(2026, 10, 13, 12, 0, tzinfo=MSK)))
    assert q.remaining("1.2.3.4") == (2, 2)
    assert q.try_consume("1.2.3.4") is True
    assert q.try_consume("1.2.3.4") is True
    assert q.try_consume("1.2.3.4") is False
    assert q.remaining("1.2.3.4") == (0, 2)


def test_q_unit_zero() -> None:
    """[S31-q-unit-zero]"""
    q = make_quota(0, Clock(datetime(2026, 10, 13, 12, 0, tzinfo=MSK)))
    assert not q.enabled
    for _ in range(50):
        assert q.try_consume("1.2.3.4") is True
    assert q.remaining("1.2.3.4") is None
    assert q._used == {}


def test_q_unit_day() -> None:
    """[S31-q-unit-day] counters reset at MSK midnight; old-day entries are dropped."""
    clock = Clock(datetime(2026, 10, 13, 23, 59, tzinfo=MSK))
    q = make_quota(2, clock)
    assert q.try_consume("a") and q.try_consume("a")
    assert q.try_consume("b")
    assert q.try_consume("a") is False
    assert len(q._used) == 2
    clock.now = datetime(2026, 10, 14, 0, 1, tzinfo=MSK)
    assert q.try_consume("a") is True
    assert q.remaining("a") == (1, 2)
    assert len(q._used) == 1
    assert all(day == clock.now.date() for day, _ in q._used)


def test_q_unit_tz() -> None:
    """[S31-q-unit-tz] 21:30 UTC is 00:30 MSK of the next day."""
    clock = Clock(datetime(2026, 10, 13, 20, 0, tzinfo=UTC))  # 23:00 MSK on the 13th
    q = make_quota(1, clock)
    assert q.try_consume("a") is True
    assert q.try_consume("a") is False
    clock.now = datetime(2026, 10, 13, 21, 30, tzinfo=UTC)  # 00:30 MSK on the 14th
    assert q.try_consume("a") is True
    assert [day for day, _ in q._used] == [datetime(2026, 10, 14).date()]


def test_q_unit_hash() -> None:
    """[S31-q-unit-hash]"""
    clock = Clock(datetime(2026, 10, 13, 12, 0, tzinfo=MSK))
    q1 = make_quota(5, clock, salt="salt-one")
    q2 = make_quota(5, clock, salt="salt-two")
    k1 = q1.client_key("203.0.113.7")
    assert re.fullmatch(r"[0-9a-f]{64}", k1)
    assert "203.0.113.7" not in k1
    assert k1 != q1.client_key("203.0.113.8")
    assert k1 != q2.client_key("203.0.113.7")
    assert q1.client_key(None) == q1.client_key(None)
    assert re.fullmatch(r"[0-9a-f]{64}", q1.client_key(None))
    q1.try_consume("203.0.113.7")
    assert all("203.0.113.7" not in key for _, key in q1._used)


def test_q_unit_thread() -> None:
    """[S31-q-unit-thread] 20 threads, limit 10 → exactly 10 successes."""
    q = make_quota(10, Clock(datetime(2026, 10, 13, 12, 0, tzinfo=MSK)))
    barrier = threading.Barrier(20)
    results: list[bool] = []
    guard = threading.Lock()

    def worker() -> None:
        barrier.wait()
        ok = q.try_consume("10.0.0.1")
        with guard:
            results.append(ok)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert len(results) == 20
    assert results.count(True) == 10
    assert q.remaining("10.0.0.1") == (0, 10)


def test_q_unit_multi_day() -> None:
    """Extra: consecutive days keep only the current day (no unbounded growth)."""
    clock = Clock(datetime(2026, 10, 13, 12, 0, tzinfo=MSK))
    q = make_quota(3, clock)
    for day in range(5):
        clock.now = datetime(2026, 10, 13, 12, 0, tzinfo=MSK) + timedelta(days=day)
        for ip in ("a", "b", "c"):
            q.try_consume(ip)
        assert len(q._used) == 3
