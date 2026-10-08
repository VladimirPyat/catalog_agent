# Быстрый старт

> Заготовка. Команды появятся по мере реализации этапов.

## Требования

## Установка зависимостей

## Подготовка `.env`

## Сборка каталога и базы данных

```bash
source scripts/dev/env.sh
uv run --locked python -m dev.catalog_build build                 # все категории
uv run --locked python -m dev.catalog_build build --category gpu  # одна категория
uv run --locked python -m dev.catalog_build extract               # только разбор атрибутов (после правки конфигов)
```

Результат — `data/catalog_ready/<slug>.csv`, отчёты — `data/catalog_ready/reports/`. Ключ `--out-dir DIR` пишет всё в другую папку (удобно для сравнения).

База данных и таксономия (CSV уже в git, поэтому шаг `build` для этого не обязателен):

```bash
source scripts/dev/env.sh
uv run --locked alembic upgrade head                          # создать/обновить схему data/db/catalog.db
uv run --locked python -m dev.catalog_build import            # загрузить все категории из data/catalog_ready/
uv run --locked python -m dev.catalog_build import --category gpu --missing mark-deleted
uv run --locked python -m dev.catalog_build taxonomy          # data/taxonomy/taxonomy.json + taxonomy.sha256
```

Импорт печатает по строке на категорию (`inserted`, `updated`, `unchanged`, `restored`, `missing`, `marked_deleted`, `values`); повторный запуск на тех же CSV ничего не меняет. `--category SLUG` можно повторять. `--missing keep` (по умолчанию) оставляет товары, которых нет в CSV, как есть и только перечисляет их; `--missing mark-deleted` помечает их удалёнными (`is_deleted`): агент и таксономия их больше не видят, а при возвращении в прайс товар восстанавливается. Другие ключи: `--csv-dir DIR`, `--db-url URL` (для `import` и `taxonomy`), `--out-dir DIR` (для `taxonomy`).

## Запуск веб-чата

## Проверки (тесты, линтеры)

```bash
scripts/dev/check.sh   # ruff + mypy + bandit + офлайн-тесты
scripts/dev/test.sh    # только тесты
```
