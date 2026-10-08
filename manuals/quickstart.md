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

Результат — `data/catalog_ready/<slug>.csv`, отчёты — `data/catalog_ready/reports/`. Ключ `--out-dir DIR` пишет всё в другую папку (удобно для сравнения). Создание БД появится на следующем шаге.

## Запуск веб-чата

## Проверки (тесты, линтеры)

```bash
scripts/dev/check.sh   # ruff + mypy + bandit + офлайн-тесты
scripts/dev/test.sh    # только тесты
```
