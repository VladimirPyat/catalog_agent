"""In-memory snapshots of result sets for the HTML results table (TTL + cap)."""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ResultsSnapshot:
    """One stored result page set for `GET /results/{token}`."""

    token: str
    conversation_id: str
    created_at: float
    rows: list[dict[str, Any]]
    count: int
    category: str | None = None


@dataclass
class ResultsSnapshotStore:
    """Process-local store; eviction on access by TTL and max entry count."""

    ttl_seconds: int
    max_entries: int
    _entries: dict[str, ResultsSnapshot] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def put(
        self,
        *,
        conversation_id: str,
        rows: list[dict[str, Any]],
        count: int,
        category: str | None = None,
    ) -> str:
        """Store a snapshot; return opaque token."""
        token = secrets.token_hex(16)
        snap = ResultsSnapshot(
            token=token,
            conversation_id=conversation_id,
            created_at=time.monotonic(),
            rows=list(rows),
            count=count,
            category=category,
        )
        with self._lock:
            self._evict_unlocked()
            self._entries[token] = snap
            self._trim_unlocked()
        return token

    def get(self, token: str) -> ResultsSnapshot | None:
        """Return snapshot or None if missing / expired."""
        if not token:
            return None
        with self._lock:
            self._evict_unlocked()
            return self._entries.get(token)

    def _evict_unlocked(self) -> None:
        now = time.monotonic()
        stale = [
            key
            for key, snap in self._entries.items()
            if now - snap.created_at > self.ttl_seconds
        ]
        for key in stale:
            del self._entries[key]

    def _trim_unlocked(self) -> None:
        if len(self._entries) <= self.max_entries:
            return
        ordered = sorted(self._entries.values(), key=lambda s: s.created_at)
        overflow = len(self._entries) - self.max_entries
        for snap in ordered[:overflow]:
            self._entries.pop(snap.token, None)
