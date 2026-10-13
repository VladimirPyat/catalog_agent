# Быстрый старт

Локальный запуск веб-чата с нуля. Деплой на сервер через Docker — раздел «Развёртывание на сервере» ниже и [deploy.md](deploy.md).

## Требования

- Python **3.12+**
- [uv](https://docs.astral.sh/uv/) (менеджер зависимостей и виртуального окружения)
- Ключ LLM-провайдера (по умолчанию **qwen** → `QWEN_API_KEY`; см. `config/llm/`)

## Установка зависимостей

Из корня репозитория:

```bash
uv sync --locked
source scripts/dev/env.sh   # TMPDIR и кэши инструментов → .cache/
```

`uv sync --locked` создаёт `.venv/` и ставит пакеты строго по `uv.lock`. Без `--locked` и без `uv add` — замок не трогаем.

## Подготовка `.env`

```bash
cp .env.example .env
```

В `.env` заполните ключ выбранного провайдера (для дефолтного конфига — `QWEN_API_KEY=…`).  
При старте приложения известные ключи из `.env` подставляются в окружение (если ещё не заданы).  
`DATABASE_URL` по умолчанию уже указывает на SQLite: `sqlite:///data/db/catalog.db`.

Ключи только в окружении / `.env`, не в YAML.

## Каталог и база данных

CSV категорий уже в git (`data/catalog_ready/`). Нужны файл БД и таксономия:

```bash
source scripts/dev/env.sh
uv run --locked alembic upgrade head
uv run --locked python -m dev.catalog_build import
uv run --locked python -m dev.catalog_build taxonomy
```

Если `data/db/catalog.db` и `data/taxonomy/taxonomy.json` уже есть (типичный случай после S0), эти шаги можно пропустить.

Полная пересборка прайса → CSV → импорт — в разделе ниже «Сборка каталога из прайса».

## Запуск веб-чата

```bash
source scripts/dev/env.sh
scripts/dev/run.sh
```

Откройте `http://127.0.0.1:8080/`.

Если порт 8080 занят:

```bash
WEB_PORT=8081 scripts/dev/run.sh
# → http://127.0.0.1:8081/
```

- Чат — HTML-форма сверху (работает и без JavaScript; кнопки уточнений с JS дописывают текст в поле); сообщения ниже, новые сверху.
- JSON API — `POST /v1/chat` (удобно для тестов и будущего Telegram-бота); история в JSON — хронологическая.
- Сессия — cookie `conversation_id` (в памяти процесса, TTL из `config/web.yaml`).
- «Очистить диалог» сбрасывает сессию на сервере (`POST /session/reset`).
- При большой выборке — ссылка на `GET /results/{token}` (таблица в памяти процесса, TTL из `web.yaml`).

Остановка: Ctrl+C в терминале со скриптом.

Прод-режим локально (лимит запросов, счётчик в шапке, без `/docs` и JSON API): `WEB_CONFIG_PATH=config/web.prod.yaml scripts/dev/run.sh`.

Офлайн-тесты UI подставляют FakeLLM через `create_app(runtime=…)` — ключ провайдера для них не нужен:

```bash
scripts/dev/check.sh
```

## Сборка каталога из прайса (по необходимости)

Когда меняется прайс или правила разбора атрибутов:

```bash
source scripts/dev/env.sh
uv run --locked python -m dev.catalog_build build                 # все категории
uv run --locked python -m dev.catalog_build build --category gpu  # одна категория
uv run --locked python -m dev.catalog_build extract               # только разбор атрибутов
```

Результат — `data/catalog_ready/<slug>.csv`, отчёты — `data/catalog_ready/reports/`.  
Затем снова `alembic upgrade head` → `import` → `taxonomy` (см. выше).

Импорт печатает по строке на категорию (`inserted`, `updated`, …); повторный запуск на тех же CSV ничего не меняет. `--missing keep` (по умолчанию) оставляет товары вне CSV; `--missing mark-deleted` помечает их удалёнными. Другие ключи: `--csv-dir`, `--db-url`, `--out-dir`.

## Развёртывание на сервере

Публичное демо работает в Docker: контейнер `app` (образ сам собирает `catalog.db` из CSV) за обратным прокси Caddy, настройки — `config/web.prod.yaml`, секреты — `.env` на сервере рядом с `compose.yaml`.

```bash
git pull --ff-only && docker compose up -d --build
```

Подготовка сервера, `.env`, кнопка «Deploy» в GitHub Actions и переход на HTTPS — в [deploy.md](deploy.md).

## Проверки (тесты, линтеры)

```bash
scripts/dev/check.sh   # ruff + mypy + bandit + офлайн-тесты
scripts/dev/test.sh    # только тесты
```
