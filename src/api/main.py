"""Фабрика FastAPI-приложения: lifespan, статика, маршруты чата."""

from __future__ import annotations

import logging
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import StrictUndefined
from sqlalchemy.orm import Session, sessionmaker

from agent.orchestrator import AgentRuntime
from agent.trace import DEFAULT_TRACES_DIR
from api.chat_service import MemorySessionStore
from api.deps import (
    build_tool_context,
    default_web_config,
    make_chat_service,
    resolve_quota_salt,
    try_build_env_runtime,
)
from api.http_common import FOREIGN_ORIGIN_DETAIL, check_same_origin
from api.results_store import ResultsSnapshotStore
from api.routes_chat import router as chat_router
from api.web_config import WebConfig
from core.log_setup import configure_logging
from core.settings import PROJECT_ROOT, load_provider_keys_from_dotenv

logger = logging.getLogger(__name__)

WEB_ROOT = Path(__file__).resolve().parents[1] / "web"


def _make_templates(config: WebConfig) -> Jinja2Templates:
    """Шаблоны Jinja2 с глобальной ``price_list_url`` для шапки всех страниц."""
    templates = Jinja2Templates(directory=str(WEB_ROOT / "templates"))
    templates.env.undefined = StrictUndefined
    templates.env.autoescape = True
    templates.env.globals["price_list_url"] = config.price_list_url or None
    return templates


def check_traces_dir_writable(path: Path) -> None:
    """Создать каталог трасс и проверить запись пробным файлом.

    ``OSError`` → ``RuntimeError`` с путём (запуск прерывается сразу, а не на
    первом ходе чата).
    """
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, prefix=".write_probe_", delete=True):
            pass
    except OSError as exc:
        raise RuntimeError(f"traces dir is not writable: {path}") from exc


async def _origin_guard(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """POST с чужим Origin/Referer → 403 (JSON для ``/v1/*``, иначе текст)."""
    if request.method == "POST" and not check_same_origin(request):
        if request.url.path.startswith("/v1/"):
            return JSONResponse(status_code=403, content={"detail": FOREIGN_ORIGIN_DETAIL})
        return PlainTextResponse(FOREIGN_ORIGIN_DETAIL, status_code=403)
    return await call_next(request)


def create_app(
    *,
    runtime: AgentRuntime | None = None,
    session_store: MemorySessionStore | None = None,
    web_config: WebConfig | None = None,
    traces_dir: Path | str | None = None,
    session_factory: Callable[[], Session] | sessionmaker[Session] | None = None,
    results_store: ResultsSnapshotStore | None = None,
) -> FastAPI:
    """Создать приложение; в тестах передайте FakeLLM `runtime` без ключей провайдера."""
    # Local `scripts/dev/run.sh`: keys often live only in `.env` (not exported).
    load_provider_keys_from_dotenv()
    config = web_config or default_web_config()
    resolved_traces = Path(traces_dir) if traces_dir is not None else DEFAULT_TRACES_DIR
    if not resolved_traces.is_absolute():
        resolved_traces = PROJECT_ROOT / resolved_traces
    resolved_results = results_store or ResultsSnapshotStore(
        ttl_seconds=config.results_snapshot_ttl_seconds,
        max_entries=config.results_snapshot_max_entries,
    )
    quota_salt, quota_salt_source = resolve_quota_salt()

    injected_runtime = runtime
    injected_factory = session_factory

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        check_traces_dir_writable(resolved_traces)
        logger.info("quota salt: %s", "from env" if quota_salt_source == "env" else "generated")
        rt = injected_runtime
        factory = injected_factory
        if rt is None:
            tool_ctx, factory = build_tool_context()
            rt = try_build_env_runtime(tool_ctx, traces_dir=resolved_traces)
            if rt is None:
                raise RuntimeError(
                    "Не удалось создать LLM-клиенты: задайте ключ провайдера "
                    "или передайте runtime= в create_app для тестов."
                )
        elif factory is None:
            factory = rt.tool_ctx.session_factory

        # Honour traces_dir override on injected runtime by replacing if needed.
        if traces_dir is not None and rt.traces_dir != resolved_traces:
            rt.traces_dir = resolved_traces

        chat_service = make_chat_service(
            rt,
            config,
            session_store=session_store,
            session_factory=factory,
            quota_salt=quota_salt,
        )
        app.state.chat_service = chat_service
        app.state.runtime = rt
        app.state.web_config = config
        app.state.traces_dir = resolved_traces
        app.state.results_store = resolved_results
        app.state.session_factory = factory
        app.state.templates = _make_templates(config)
        logger.info(
            "chat app ready host=%s port=%s traces=%s",
            config.host,
            config.port,
            resolved_traces,
        )
        yield

    if config.openapi_enabled:
        app = FastAPI(title="catalog_agent", lifespan=lifespan)
    else:
        app = FastAPI(
            title="catalog_agent",
            lifespan=lifespan,
            docs_url=None,
            redoc_url=None,
            openapi_url=None,
        )
    app.middleware("http")(_origin_guard)
    static_dir = WEB_ROOT / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    app.include_router(chat_router)

    # Eager state for TestClient when lifespan already ran with injections:
    # also set defaults so imports of `app` work before startup in some tooling.
    app.state.web_config = config
    app.state.traces_dir = resolved_traces
    app.state.results_store = resolved_results
    app.state.templates = _make_templates(config)
    if injected_runtime is not None:
        factory = injected_factory or injected_runtime.tool_ctx.session_factory
        if traces_dir is not None:
            injected_runtime.traces_dir = resolved_traces
        app.state.runtime = injected_runtime
        app.state.session_factory = factory
        app.state.chat_service = make_chat_service(
            injected_runtime,
            config,
            session_store=session_store,
            session_factory=factory,
            quota_salt=quota_salt,
        )

    return app


app = create_app()
