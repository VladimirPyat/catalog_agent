"""Дневной лимит пользовательских запросов на IP (в памяти процесса, соль + HMAC)."""

from __future__ import annotations

import hashlib
import hmac
import threading
from collections.abc import Callable
from datetime import date, datetime
from zoneinfo import ZoneInfo

UNKNOWN_CLIENT = "unknown"


class QuotaExceededError(Exception):
    """Лимит запросов на сегодня исчерпан; ``limit`` — дневной лимит."""

    def __init__(self, limit: int) -> None:
        """``limit`` — дневной лимит запросов на IP."""
        super().__init__(f"daily request quota exhausted (limit={limit})")
        self.limit = limit


def quota_exceeded_detail(limit: int) -> str:
    """Текст баннера / JSON ``detail`` при исчерпанном дневном лимите."""
    return f"Лимит запросов на сегодня исчерпан ({limit}). Попробуйте завтра."


class DailyRequestQuota:
    """Счётчики запросов ``{(дата, hmac(ip)): использовано}`` за текущие сутки.

    Сутки — по ``timezone`` (IANA). Записи прошлых дат удаляются при каждом
    обращении. Сырые IP и ключи не хранятся в логах; ``limit == 0`` — лимит
    выключен (ничего не считается и не хранится).
    """

    def __init__(
        self,
        *,
        limit: int,
        salt: str,
        timezone: str,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        """``clock`` возвращает aware-время (для тестов); по умолчанию — ``datetime.now(tz)``."""
        if limit < 0:
            raise ValueError(f"quota limit must be >= 0: {limit}")
        self._limit = limit
        self._salt = salt.encode("utf-8")
        self._tz = ZoneInfo(timezone)
        self._clock = clock or (lambda: datetime.now(self._tz))
        self._used: dict[tuple[date, str], int] = {}
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        """Лимит включён (``limit > 0``)."""
        return self._limit > 0

    @property
    def limit(self) -> int:
        """Дневной лимит запросов на IP."""
        return self._limit

    def client_key(self, ip: str | None) -> str:
        """HMAC-SHA256 (hex) адреса с солью; без адреса — ключ для ``"unknown"``."""
        value = (ip or UNKNOWN_CLIENT).encode("utf-8")
        return hmac.new(self._salt, value, hashlib.sha256).hexdigest()

    def try_consume(self, ip: str | None) -> bool:
        """Списать один запрос; ``False``, если лимит на сегодня исчерпан."""
        if not self.enabled:
            return True
        key = self.client_key(ip)
        with self._lock:
            today = self._today_unlocked()
            used = self._used.get((today, key), 0)
            if used >= self._limit:
                return False
            self._used[(today, key)] = used + 1
            return True

    def remaining(self, ip: str | None) -> tuple[int, int] | None:
        """``(осталось, лимит)`` на сегодня; ``None``, если лимит выключен."""
        if not self.enabled:
            return None
        key = self.client_key(ip)
        with self._lock:
            today = self._today_unlocked()
            used = self._used.get((today, key), 0)
        return max(0, self._limit - used), self._limit

    def _today_unlocked(self) -> date:
        """Текущая дата по поясу лимита; удаляет счётчики прошлых дат."""
        now = self._clock()
        today = now.astimezone(self._tz).date() if now.tzinfo is not None else now.date()
        stale = [k for k in self._used if k[0] != today]
        for k in stale:
            del self._used[k]
        return today
