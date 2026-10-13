# Two stages on the same base image so the venv paths match.
# builder: deps + catalog.db built from tracked data/catalog_ready/*.csv (dev/ is used only here).
# runtime: venv + catalog.db + runtime code; no dev/, tests/, docs/, agent_docs/, .env.
ARG PYTHON_IMAGE=python:3.12.3-slim

FROM ghcr.io/astral-sh/uv:0.9.24 AS uv

FROM ${PYTHON_IMAGE} AS builder
COPY --from=uv /uv /uvx /bin/
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/ src/
COPY dev/ dev/
COPY config/ config/
COPY alembic/ alembic/
COPY alembic.ini ./
COPY data/catalog_ready/ data/catalog_ready/
ENV PYTHONPATH=/app/src:/app \
    DATABASE_URL=sqlite:///data/db/catalog.db
RUN mkdir -p data/db \
    && .venv/bin/alembic upgrade head \
    && .venv/bin/python -m dev.catalog_build import

FROM ${PYTHON_IMAGE} AS runtime
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --home-dir /app app
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/data/db/catalog.db /app/data/db/catalog.db
COPY src/ src/
COPY config/ config/
COPY alembic/ alembic/
COPY alembic.ini ./
COPY scripts/deploy/ scripts/deploy/
RUN chmod 0755 scripts/deploy/entrypoint.sh \
    && mkdir -p data/traces \
    && chown -R app:app data
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONPATH=/app/src \
    PYTHONUNBUFFERED=1 \
    DATABASE_URL=sqlite:///data/db/catalog.db \
    WEB_CONFIG_PATH=config/web.prod.yaml
USER app
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=90s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=3)"]
ENTRYPOINT ["/app/scripts/deploy/entrypoint.sh"]
