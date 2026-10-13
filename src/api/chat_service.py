"""Channel-agnostic ChatService поверх `handle_turn` + in-memory сессии с TTL."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from agent.models import AgentReply, SessionState
from agent.orchestrator import AgentRuntime, handle_turn
from api.cards_enrich import enrich_cards
from api.quota import DailyRequestQuota, QuotaExceededError
from api.web_config import WebConfig
from catalog.filters import category_list
from catalog.query import PRICE_KEY, find_product_ids

logger = logging.getLogger(__name__)

WEB_CHANNEL = "web"
LOCK_WAIT_SECONDS = 120.0

FORCED_REASON = "forced"
# Reply outcomes that keep the user request open (next turn is free).
_OPEN_CLARIFY_REASONS = frozenset({"too_many", "rephrase"})
_CLOSING_REFUSALS = frozenset(
    {"out_of_scope", "category_unsupported", "multiclass_unsupported", "abuse_suspect"}
)
FORCED_RESULTS_TEMPLATE = (
    "Уточнения не помогли сузить выбор. Показываю, что нашлось{in_category} "
    "по текущим фильтрам: {count} позиций."
)
FORCED_EMPTY_MESSAGE = (
    "Не получилось подобрать товары по этим уточнениям. "
    "Начните, пожалуйста, новый запрос."
)


class SessionBusyError(Exception):
    """Не удалось получить блокировку сессии за отведённое время."""


class EmptyTextError(Exception):
    """Строго пустой текст (`""` / None) для JSON-пути — HTTP 400.

    Только пробелы не сюда: их пропускаем в `handle_turn` → `bad_input`.
    """


class ChatMessage(BaseModel):
    """Видимое сообщение истории для UI / JSON."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    text: str
    status: str | None = None
    reason: str | None = None
    trace_id: str | None = None
    cards: list[dict[str, Any]] = Field(default_factory=list)
    options: list[dict[str, Any]] = Field(default_factory=list)
    products: list[dict[str, int]] = Field(default_factory=list)
    count: int | None = None
    results_token: str | None = None
    category_label: str | None = None


class HintsPayload(BaseModel):
    """Подсказки каталога для сайдбара."""

    model_config = ConfigDict(extra="forbid")

    categories: list[dict[str, Any]] = Field(default_factory=list)
    filters: list[dict[str, Any]] = Field(default_factory=list)


class ChatTurnResult(BaseModel):
    """Результат одного хода ChatService."""

    model_config = ConfigDict(extra="forbid")

    reply: AgentReply
    cards: list[dict[str, Any]] = Field(default_factory=list)
    messages: list[ChatMessage] = Field(default_factory=list)
    hints: HintsPayload = Field(default_factory=HintsPayload)


@dataclass
class _StoredSession:
    state: SessionState
    messages: list[ChatMessage] = field(default_factory=list)
    updated_at: float = field(default_factory=time.monotonic)
    request_open: bool = False
    clarify_streak: int = 0


class MemorySessionStore:
    """In-memory сессии с TTL eviction при доступе."""

    def __init__(self, *, ttl_seconds: int, max_history_messages: int) -> None:
        """``ttl_seconds`` — TTL сессии; ``max_history_messages`` — сколько сообщений хранить."""
        self._ttl = ttl_seconds
        self._max_history = max_history_messages
        self._sessions: dict[tuple[str, str], _StoredSession] = {}
        self._locks: dict[tuple[str, str], threading.Lock] = {}
        self._meta = threading.Lock()

    def _lock_for(self, key: tuple[str, str]) -> threading.Lock:
        with self._meta:
            lock = self._locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._locks[key] = lock
            return lock

    def _evict_if_stale(self, key: tuple[str, str]) -> None:
        stored = self._sessions.get(key)
        if stored is None:
            return
        if time.monotonic() - stored.updated_at > self._ttl:
            del self._sessions[key]

    def get_or_create(self, channel: str, conversation_id: str) -> _StoredSession:
        """Вернуть сессию (просроченная вытесняется) или создать пустую."""
        key = (channel, conversation_id)
        self._evict_if_stale(key)
        stored = self._sessions.get(key)
        if stored is None:
            stored = _StoredSession(state=SessionState())
            self._sessions[key] = stored
        return stored

    def save(self, channel: str, conversation_id: str, stored: _StoredSession) -> None:
        """Сохранить сессию: обрезать историю до лимита и обновить время доступа."""
        key = (channel, conversation_id)
        if len(stored.messages) > self._max_history:
            stored.messages = stored.messages[-self._max_history :]
        stored.updated_at = time.monotonic()
        self._sessions[key] = stored

    def reset(self, channel: str, conversation_id: str) -> None:
        """Удалить сессию (без блокировки; блокирует вызывающий)."""
        key = (channel, conversation_id)
        self._sessions.pop(key, None)

    def acquire(self, channel: str, conversation_id: str) -> threading.Lock:
        """Блокировка на пару (channel, conversation_id); ждать до LOCK_WAIT_SECONDS."""
        lock = self._lock_for((channel, conversation_id))
        if not lock.acquire(timeout=LOCK_WAIT_SECONDS):
            raise SessionBusyError(
                "Сессия занята другим запросом; повторите через минуту."
            )
        return lock


class ChatService:
    """Один ход: сессия → handle_turn → карточки → hints."""

    def __init__(
        self,
        *,
        runtime: AgentRuntime,
        store: MemorySessionStore,
        web_config: WebConfig,
        session_factory: Callable[[], Session] | None = None,
        quota: DailyRequestQuota | None = None,
    ) -> None:
        """``quota`` — дневной лимит запросов на IP; ``None`` → лимит выключен."""
        self._runtime = runtime
        self._store = store
        self._web_config = web_config
        self._session_factory = session_factory or runtime.tool_ctx.session_factory
        self._quota = quota or DailyRequestQuota(
            limit=0, salt="", timezone=web_config.quota_timezone
        )

    def handle(
        self,
        channel: str,
        conversation_id: str,
        text: str,
        *,
        allow_empty: bool = False,
        remove_filters: Sequence[str] | None = None,
        client_ip: str | None = None,
    ) -> ChatTurnResult:
        """Обработать пользовательский текст.

        Строго пустой (`None` / `""`) → EmptyTextError (JSON 400), если не
        ``allow_empty``. Только пробелы доходят до ``handle_turn`` / gate как
        ``bad_input`` (HTTP 200). HTML-баннер для пустого ввода — в routes.
        Текст обрезается до ``max_message_chars``.

        ``remove_filters`` — ключи фильтров (чипы «Уже учтено»), которые до
        ``handle_turn`` убираются из сохранённого ``SessionState.applied``
        (только в фазе ``search``). Без текста удаления нет: пустой текст
        отклоняется раньше.

        Новый пользовательский запрос (нет открытого) списывает единицу лимита
        ``client_ip``; лимит исчерпан → ``QuotaExceededError`` до вызова агента
        (сессия и история не меняются). После ответа агента действует предел
        уточнений подряд (``max_clarify_streak``).
        """
        if not allow_empty and (text is None or text == ""):
            raise EmptyTextError("Текст сообщения не должен быть пустым.")
        normalized = (text or "").strip()[: self._web_config.max_message_chars]

        lock = self._store.acquire(channel, conversation_id)
        try:
            stored = self._store.get_or_create(channel, conversation_id)
            applied_before = dict(stored.state.applied)
            _apply_filter_removals(
                stored.state,
                remove_filters,
                channel=channel,
                conversation_id=conversation_id,
            )
            if (
                normalized
                and not stored.request_open
                and not self._quota.try_consume(client_ip)
            ):
                stored.state.applied = applied_before
                raise QuotaExceededError(self._quota.limit)
            reply = handle_turn(normalized, stored.state, self._runtime)
            stored.state = SessionState.model_validate(reply.state)
            reply = self._apply_loop_cap(stored, reply, conversation_id=conversation_id)
            _update_request_open(stored, reply)

            product_ids = [int(p["id"]) for p in reply.products if "id" in p]
            # Chat UI cap = agent too_many threshold (config/agent.yaml max_results).
            card_cap = self._runtime.config.max_results
            cards = enrich_cards(self._session_factory, product_ids)[:card_cap]
            products = list(reply.products)[:card_cap]

            user_msg = ChatMessage(role="user", text=normalized)
            assistant_msg = ChatMessage(
                role="assistant",
                text=reply.message,
                status=reply.status,
                reason=reply.reason,
                trace_id=reply.trace_id,
                cards=cards,
                options=list(reply.options),
                products=products,
                count=reply.count,
                category_label=self._category_label(reply.category),
            )
            stored.messages.append(user_msg)
            stored.messages.append(assistant_msg)
            self._store.save(channel, conversation_id, stored)

            hints = self._build_hints(stored)
            return ChatTurnResult(
                reply=reply,
                cards=cards,
                messages=list(stored.messages),
                hints=hints,
            )
        finally:
            lock.release()

    def reset(self, channel: str, conversation_id: str) -> None:
        """Сбросить сессию под блокировкой; занята дольше лимита — ``SessionBusyError``."""
        lock = self._store.acquire(channel, conversation_id)
        try:
            self._store.reset(channel, conversation_id)
        finally:
            lock.release()

    def get_messages(self, channel: str, conversation_id: str) -> list[ChatMessage]:
        """Копия истории сообщений сессии (хронологический порядок)."""
        lock = self._store.acquire(channel, conversation_id)
        try:
            stored = self._store.get_or_create(channel, conversation_id)
            return list(stored.messages)
        finally:
            lock.release()

    def get_hints(self, channel: str, conversation_id: str) -> HintsPayload:
        """Подсказки для сайдбара: категории и фасеты текущей search-фазы."""
        lock = self._store.acquire(channel, conversation_id)
        try:
            stored = self._store.get_or_create(channel, conversation_id)
            return self._build_hints(stored)
        finally:
            lock.release()

    def get_session_snapshot(
        self, channel: str, conversation_id: str
    ) -> tuple[list[ChatMessage], HintsPayload, SessionState]:
        """Сообщения + hints + agent state (для HTML GET)."""
        lock = self._store.acquire(channel, conversation_id)
        try:
            stored = self._store.get_or_create(channel, conversation_id)
            return list(stored.messages), self._build_hints(stored), stored.state
        finally:
            lock.release()

    def set_results_token(
        self,
        channel: str,
        conversation_id: str,
        *,
        trace_id: str | None,
        token: str,
    ) -> None:
        """Привязать токен таблицы результатов к ответу ``results`` с этим ``trace_id``."""
        lock = self._store.acquire(channel, conversation_id)
        try:
            stored = self._store.get_or_create(channel, conversation_id)
            for msg in reversed(stored.messages):
                if msg.role != "assistant" or msg.status != "results":
                    continue
                if trace_id is not None and msg.trace_id != trace_id:
                    continue
                msg.results_token = token
                break
            self._store.save(channel, conversation_id, stored)
        finally:
            lock.release()

    def quota_status(self, client_ip: str | None) -> dict[str, int] | None:
        """Счётчик для шапки ``{"remaining", "limit"}`` или ``None``.

        ``None``, если лимит выключен или ``show_quota_counter: false``.
        """
        if not self._web_config.show_quota_counter:
            return None
        status = self._quota.remaining(client_ip)
        if status is None:
            return None
        remaining, limit = status
        return {"remaining": remaining, "limit": limit}

    def _apply_loop_cap(
        self,
        stored: _StoredSession,
        reply: AgentReply,
        *,
        conversation_id: str,
    ) -> AgentReply:
        """Счёт уточнений подряд; на ``max_clarify_streak``-м — принудительный вывод.

        ``clarify`` → +1; ``error`` / ``bad_input`` → без изменений; прочее → 0.
        При достижении предела ответ заменяется (тот же ``trace_id``): товары
        текущей категории по применённым фильтрам (``results`` / ``forced``)
        или просьба начать новый запрос (``clarify`` / ``forced``, состояние
        сброшено). ``stored.state`` обновляется под новый ответ.
        """
        if reply.status == "clarify":
            stored.clarify_streak += 1
        elif reply.status not in ("error", "bad_input"):
            stored.clarify_streak = 0
        cap = self._web_config.max_clarify_streak
        if cap <= 0 or stored.clarify_streak < cap:
            return reply
        stored.clarify_streak = 0

        state = stored.state
        category = state.category
        total = 0
        ids: list[int] = []
        if category:
            filters = {k: v for k, v in state.applied.items() if isinstance(v, Mapping)}
            try:
                with self._session_factory() as session:
                    total, ids = find_product_ids(
                        session,
                        category,
                        filters,
                        availability_order=list(self._runtime.config.availability_order),
                        limit=self._runtime.config.max_ids,
                    )
            except (ValueError, SQLAlchemyError):
                logger.exception("loop_cap query failed category=%s", category)
                total, ids = 0, []

        logger.info(
            "loop_cap forced conv=%s category=%s count=%s",
            conversation_id[:8],
            category,
            total,
        )
        if category and total > 0:
            new_state = state.model_copy(
                update={
                    "phase": "classify",
                    "clarify_used": False,
                    "count": total,
                    "ids": ids,
                    "options": [],
                }
            )
            label = self._category_label(category)
            in_category = f" в категории «{label}»" if label else ""
            stored.state = new_state
            return AgentReply(
                status="results",
                reason=FORCED_REASON,
                message=FORCED_RESULTS_TEMPLATE.format(in_category=in_category, count=total),
                category=category,
                applied=dict(state.applied),
                count=total,
                products=[{"id": i} for i in ids],
                state=new_state.snapshot(),
                trace_id=reply.trace_id,
            )
        reset_state = SessionState(mode=state.mode)
        stored.state = reset_state
        return AgentReply(
            status="clarify",
            reason=FORCED_REASON,
            message=FORCED_EMPTY_MESSAGE,
            products=[],
            options=[],
            state=reset_state.snapshot(),
            trace_id=reply.trace_id,
        )

    def _category_label(self, slug: str | None) -> str | None:
        """Подпись категории из таксономии; ``None`` без slug или для неизвестного slug."""
        if not slug:
            return None
        cat = self._runtime.tool_ctx.taxonomy.category(slug)
        return cat.label if cat is not None else None

    def _build_hints(self, stored: _StoredSession) -> HintsPayload:
        tax = self._runtime.tool_ctx.taxonomy
        categories = [
            {
                "slug": c["slug"],
                "label": c["label"],
                "product_count": c["product_count"],
            }
            for c in category_list(tax)
        ]
        filters = self._hint_filters(stored)
        return HintsPayload(categories=categories, filters=filters)

    def _hint_filters(self, stored: _StoredSession) -> list[dict[str, Any]]:
        state = stored.state
        if state.phase != "search" or not state.category:
            return []

        # Prefer facets from the last assistant reply / state.options.
        source = state.options
        if not source:
            for msg in reversed(stored.messages):
                if msg.role == "assistant" and msg.options:
                    source = msg.options
                    break

        if source:
            return _simplify_facets(source)

        cat = self._runtime.tool_ctx.taxonomy.category(state.category)
        if cat is None:
            return []
        facets: list[dict[str, Any]] = []
        for attr in cat.attributes:
            if attr.key == PRICE_KEY:
                continue
            values = [{"value": v.value, "count": v.count} for v in attr.values]
            if not values:
                continue
            facets.append(
                {
                    "key": attr.key,
                    "label": attr.label,
                    "values": values,
                }
            )
        return facets


def _update_request_open(stored: _StoredSession, reply: AgentReply) -> None:
    """Открыт ли пользовательский запрос после итогового ответа (следующий ход бесплатен).

    ``clarify`` ``too_many`` / ``rephrase`` и ``error`` — открыт; ``results``,
    ``clarify`` ``empty`` / ``forced`` и отказы — закрыт; ``bad_input`` — без изменений.
    """
    if reply.status == "bad_input":
        return
    if reply.status == "error":
        stored.request_open = True
    elif reply.status == "clarify":
        stored.request_open = reply.reason in _OPEN_CLARIFY_REASONS
    elif reply.status == "results" or reply.status in _CLOSING_REFUSALS:
        stored.request_open = False


def _apply_filter_removals(
    state: SessionState,
    remove_filters: Sequence[str] | None,
    *,
    channel: str,
    conversation_id: str,
) -> None:
    """Убрать ключи ``remove_filters`` из ``state.applied`` (только в фазе ``search``).

    Ключи нормализуются (strip, без пустых, без повторов). Неизвестные ключи и
    любые ключи вне фазы ``search`` игнорируются. ``count`` / ``ids`` /
    ``options`` / ``category`` не меняются. В лог — только ключи, не значения.
    """
    if not remove_filters:
        return
    keys: list[str] = []
    for raw in remove_filters:
        key = str(raw).strip()
        if key and key not in keys:
            keys.append(key)
    if not keys:
        return
    removed: list[str] = []
    ignored: list[str] = []
    if state.phase == "search":
        applied = dict(state.applied)
        for key in keys:
            if key in applied:
                del applied[key]
                removed.append(key)
            else:
                ignored.append(key)
        state.applied = applied
    else:
        ignored = list(keys)
    logger.info(
        "remove_filters channel=%s conv=%s phase=%s removed=%s ignored=%s",
        channel,
        conversation_id[:8],
        state.phase,
        removed,
        ignored,
    )


def _simplify_facets(options: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Привести get_options-фасеты к `{key, label, values:[{value,count}]}`."""
    out: list[dict[str, Any]] = []
    for facet in options:
        if not isinstance(facet, dict):
            continue
        key = facet.get("key")
        if key == PRICE_KEY:
            continue
        label = facet.get("label") or key or ""
        raw_values = facet.get("values") or []
        values: list[dict[str, Any]] = []
        if isinstance(raw_values, list):
            for item in raw_values:
                if isinstance(item, dict) and "value" in item:
                    values.append(
                        {
                            "value": item["value"],
                            "count": int(item.get("count") or 0),
                        }
                    )
        out.append({"key": key, "label": label, "values": values})
    return out
