# Eval в Google Colab

Как прогнать датасет v1 на реальных провайдерах LLM (openai / nvidia / gemini) в Colab, не поднимая веб-UI.

## Что нужно локально

1. Собранный каталог: `data/db/catalog.db`, `data/catalog_ready/*.csv`, `data/taxonomy/taxonomy.sha256`.
2. Датасет: черновик `agent_docs/drafts/eval_dataset_v1_draft.csv` или после ревью — `data/eval/dataset/v1/dataset_v1.csv`.
3. Пакет `dev/eval/` (harness).

Проверка оракула и gate (офлайн):

```bash
source scripts/dev/env.sh
uv run --locked python -m dev.eval prepare-work
# после вашего ✅ ревью review_v1.csv:
uv run --locked python -m dev.eval freeze --dataset data/eval/work/dataset_v1_work.csv --reviewer you
```

Сборка папки для Drive:

```bash
uv run --locked python -m dev.eval bundle
```

Результат: `dev/colab_eval/catalog_agent/` (в git не коммитится). Скопируйте **содержимое** этой папки в Google Drive как `MyDrive/catalog_agent` (рядом должны лежать `src/`, `dev/`, `catalog/`, `dataset/`, `config/`, `bundle_meta.json`).

Ноутбук: `dev/colab_eval/eval_colab.ipynb` — откройте в Colab (или скопируйте рядом с бандлом).

## Секреты Colab

В Secrets проекта Colab задайте (без вывода в ячейки):

- `OPENAI_API_KEY`
- `NVIDIA_API_KEY`
- `GEMINI_API_KEY`
- `QWEN_API_KEY` — опционально, для сверки с локальным прогоном

Ячейка ноутбука кладёт их в `os.environ`. Значения ключей не печатайте.

## Ячейки ноутбука

1. **Mount Drive** — `ROOT = /content/drive/MyDrive/catalog_agent`, `sys.path` ← `ROOT/src`, `ROOT`.
2. **Install missing** — только отсутствующие импорты (`rapidfuzz`, `pydantic-settings`). Не ставить fastapi / alembic / openpyxl / ruff / pytest / uv.
3. **Preflight файлов** — наличие `catalog.db`, пяти CSV, `dataset_v1.csv`, `taxonomy.sha256`, `bundle_meta.json`, кода `src/` и `dev/eval`.
4. **Secrets** — загрузка ключей.
5. **Probe** — список `PROVIDERS`; для каждого: `/models` + крошечный tool-call. Сломанный провайдер закомментируйте в списке.
   - **5b. Список моделей** — печатает все id из `/models` для каждого доступного провайдера (`FILTER` — фильтр по подстрокам). Запустите один раз и по этому списку поправьте кандидатов в ячейке 6.
6. **Выбор моделей** — для каждого провайдера списки кандидатов по уровням (`big` / `small`, у Gemini ещё `lite`). Берётся первый кандидат, который есть в `/models` вашего ключа; если ни одного нет — уровень пропускается (у Gemini на бесплатном тарифе обычно доступны только flash-модели). Списки можно править прямо в ячейке; итог печатается как `RUN_MATRIX`. В кандидатах только модели с надёжным вызовом инструментов; gpt-5* и o* не подходят — клиент шлёт `temperature=0`, а эти модели принимают только значение по умолчанию. Каждая выбранная модель проходит мини-пробу с вызовом инструмента; не прошедшие в `RUN_MATRIX` не попадают.
7. **Run** — для каждой строки `RUN_MATRIX` прогон в режиме `dual` (режим `single` отложен: заметного выигрыша по скорости нет, качество ниже). `INTER_CASE_DELAY` — пауза между кейсами для бесплатных тарифов (Gemini, NVIDIA). Resume: готовые кейсы пропускаются, `turns.jsonl` только дописывается. После `max_consecutive_errors` (по умолчанию 3) прогон останавливается (квота) — повторите позже.
8. **Сводка** — таблица по всем прогонам (case pass, точность, задержки, токены); `machine.csv`, `human.csv`, `summary.md` лежат в папке каждого прогона.

`DATABASE_URL` в Colab:

`sqlite:////content/drive/MyDrive/catalog_agent/catalog/catalog.db`

## Resume

Папка прогона: `results/<provider>/<model_slug>/<mode>/v1/` (`mode` = `dual` или `single`).

- Кейс считается готовым, если в последней попытке `run_error` пуст.
- Повторный запуск той же ячейки догоняет только незавершённые / ошибочные кейсы.
- Старые попытки в `turns.jsonl` не затираются.

## Как забрать результаты

Скопируйте с Drive обратно в репозиторий:

`data/eval/results/<provider>/<model>/<mode>/v1/`

(`data/eval/results/` в git игнорируется.) Локально можно пересчитать отчёты:

```bash
uv run --locked python -m dev.eval score \
  --turns data/eval/results/<provider>/<model>/<mode>/v1/turns.jsonl \
  --dataset data/eval/dataset/v1/dataset_v1.csv
```

## Локальный A/B (qwen): модель × режим

Четыре прогона в разные папки (resume не смешивает). В `summary.md` — wall-clock latency на кейс и токены.

```bash
DS=data/eval/work/dataset_v1_work.csv   # или frozen v1 после freeze
for model in qwen-plus qwen-flash; do
  for mode in dual single; do
    uv run --locked python -m dev.eval run \
      --provider qwen --model "$model" --mode "$mode" \
      --dataset "$DS"
  done
done
```

## Локальный smoke без LLM

```bash
uv run --locked python -m dev.eval run --provider fake --fake --mode dual \
  --dataset agent_docs/drafts/eval_dataset_v1_draft.csv \
  --results-root data/eval/results
```

Это проверяет harness (resume, jsonl, score), а не качество агента.
