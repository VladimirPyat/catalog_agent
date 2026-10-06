Агент-подборщик ПК-комплектующих: подготовка проекта и укрупнённый план

Принятые решения





Данные: Regard.ru. Свой парсер на httpx и selectolax с вежливым режимом: проверка robots.txt, ограничение частоты запросов, кэш сырого HTML. Обход антибот-защиты не делаем. Если сайт закроют, фиксируем это в BLOCKED.md и переходим на запасной вариант — датасет docyx/pc-part-dataset через тот же интерфейс импорта.



БД: SQLite, SQLAlchemy 2 и Alembic (render_as_batch). Схема EAV по ТЗ с одной правкой: в product_attributes добавляем value_num REAL NULL и unit, иначе фильтры $gte и $lte по строкам работать не будут.



LLM: один OpenAI-совместимый клиент (пакет openai, адрес base_url задаётся в конфиге, ключ берётся только из .env), шаблон из llm-wrapper-design.mdc.



Агент: собственный цикл вызова инструментов (без LangChain), не больше 6 шагов, каждому вызову инструмента обязательно соответствует результат, ошибки возвращаются модели как структурированные наблюдения.



Интерфейс: FastAPI + Jinja2 + vanilla JS в src/web/. Streamlit из ТЗ заменяем на этот вариант, потому что правила проекта уже настроены под Jinja2.

Ключевые архитектурные принципы

Учитываем найденное в интернете: ShopTalk, ProductAgent, CartChatter, pcbuildsage.





Состояние диалога (SearchState: категория, фильтры, теги) хранит код, а не LLM. Модель только предлагает операции «добавить / заменить / снять фильтр».



Каждое имя и значение фильтра проверяется по taxonomy.json. Неизвестное значение не исполняется: модели возвращается ошибка со списком допустимых значений.



ask_user — это не блокирующий инструмент, а финальный ответ агента со статусом. Ответ имеет форму AgentReply{status: results|clarify|compromise|out_of_scope, message, options[], products[]}, а кнопки в уточнении берутся из каталога вместе с числом подходящих товаров.



Решение об уточнении зависит от неопределённости (не заполнен ни один из important_filters), а не только от количества кандидатов.



Если ничего не нашлось, вызывается find_nearest: код ослабляет фильтры по порядку relax_priority и сообщает, что именно ослаблено.



Каждый ход пишется в журнал трассировки JSONL: промпт, вызовы инструментов, состояние, задержка, токены.

flowchart LR
  User --> WebUI
  WebUI --> AgentLoop
  AgentLoop -->|"tool calls JSON"| Tools
  AgentLoop <-->|chat| LLMClient
  Tools --> Validator
  Validator -->|valid| Executor
  Validator -->|"error plus allowed values"| AgentLoop
  Validator --> Taxonomy["taxonomy.json cache"]
  Executor -->|ORM| SQLite
  AgentLoop --> SearchState
  Scraper["Regard scraper"] --> RawCache["data/raw"] --> Importer --> SQLite
  SQLite --> TaxonomyBuilder --> Taxonomy

Уточнённый укрупнённый план (около 2 недель)





Этап 0. Подготовка (0,5–1 день). Папки, документы, pyproject.toml и зависимости (только после вашего подтверждения), модели SQLAlchemy, первая миграция Alembic, конфиги. Готово, когда alembic upgrade head выполняется и есть тест на вставку и чтение.



Этап 1. Данные Regard (2–3 дня).





Разведка robots.txt и устройства страниц.



Парсер: сначала сырой HTML в кэш, затем отдельный разбор (так можно повторять разбор без сети).



Нормализация через config/units.yaml и config/attribute_aliases.yaml.



Импорт 5 категорий по 100–200 товаров.



Теги по правилам из config/tag_rules.yaml, детерминированно, без LLM.



Готово, когда SELECT по видеокартам с числовыми фильтрами работает.



Этап 2. Таксономия (1 день). Скрипт scripts/build_taxonomy.py собирает category_attributes, tag_rules и config/categories.yaml (important_filters, display_threshold, refiners, relax_priority) в taxonomy.json. Сленг («видюха», «материнка») и словарь «задача → теги» лежат в config/synonyms.yaml.



Этап 3. Исполнитель (1–2 дня). Инструменты navigate_catalog, get_options, get_products, find_nearest; конструктор запросов EAV на ORM с операторами $eq, $in, $gte, $lte; модульные тесты без LLM.



Этап 4. Агент (2–3 дня).





Транспорт и YAML-описание задачи, версионируемый промпт в src/llm/prompts/, few-shot примеры.



Цикл агента с SearchState и ограничением шагов, режим CLI.



Тесты на заглушке LLM (заранее записанные вызовы инструментов).



Этап 5. Интерфейс (1–2 дня). Чат, кнопки для clarify, карточки товаров, блок компромисса, сворачиваемая трассировка; сессия хранится в памяти по cookie.



Этап 6. Оценка и доводка (2–3 дня).





Набор data/eval/queries.yaml из 30–40 запросов: точные, неполные, по тегам, с компромиссом, вне каталога, многоходовые.



Проверяем структурированное состояние (категория, фильтры, статус), а не текст ответа.



Скрипт scripts/run_eval.py; цель — 80% и выше.

Что делаю после вашего подтверждения (роль Planner, этап 0, фаза A)





Структура папок (пустые помечаются .gitkeep):





код: src/{core,db,catalog,agent,llm/{tasks,prompts},ingest/regard,api,web/{templates,static}};



конфиги, миграции, скрипты: config/, alembic/ (создаётся на этапе 0 через Coder), scripts/;



тесты: tests/{unit,integration,web};



данные: data/{raw,db,taxonomy,eval}, logs/;



документы агентов: agent_docs/{plans,contracts,instructions,drafts/cursor_rules,progress,reports};



руководства: manuals/.



Документы:





README.md на русском;



заготовки manuals/{index,architecture,configuration_guide,quickstart}.md;



agent_docs/plans/master_plan.md — план выше;



agent_docs/plans/stack.md — стек, список зависимостей на подтверждение, команды;



agent_docs/contracts/index.md — перечень будущих контрактов: db_schema, taxonomy, tools_api, agent_protocol, llm_engine, web_ui, eval;



agent_docs/progress/stage_0.md.



Зависимости на подтверждение (через uv add, ставятся только после вашего ✅):





основные: fastapi, uvicorn, jinja2, sqlalchemy, alembic, pydantic, pydantic-settings, pyyaml, openai, httpx, selectolax;



для разработки: pytest, ruff, mypy, bandit, types-PyYAML.



.gitignore:





убрать: разделы Gradle и Node;



добавить: data/raw/, data/db/*.sqlite*, data/taxonomy/*.json, data/eval/results/, logs/, .ruff_cache/, .mypy_cache/, .coverage, htmlcov/, .env.* с исключением !.env.example, _migration/;



проверить, что *.sql не задевает нужное;



вопрос к вам: сейчас .cursor/ целиком в игноре, поэтому правила не версионируются. Предлагаю перенести это в комментарий и решить вам.



.env.example: LLM_API_KEY= и DATABASE_URL=sqlite:///data/db/catalog.sqlite.

Правила .cursor/: предложение (черновики в agent_docs/drafts/cursor_rules/, в .cursor/ копируете вы)





Оставить без изменений:





invariants.mdc, documentation.mdc, planner-instructions.mdc;



backend-coding.mdc, backend-linting.mdc, backend-testing.mdc;



review-process.mdc, review-criteria.mdc, bugfix.mdc;



команды docs-create-diff, prune-domain-rules;



агенты planer, coder, tester, code-reviewer, bug-fixer (в coder.md и planer.md поправить упоминание frontend/).



Переписать под проект:





paths-access.mdc — новая карта папок вместо винных owner_eval, static/wines, ProductService, front_migration, tmp/search_queries;



tooling.mdc — убрать Docker/Postgres и owner_eval; добавить парсер, build_taxonomy, run_eval, Alembic для SQLite; сетевой доступ к Regard только с вашего ✅;



agent-delegation.mdc — исправить корень проекта /work/lct_vine_final на /work/catalog_agent;



llm-wrapper-design.mdc — убрать OCR и сомелье, добавить раздел об агенте с инструментами;



frontend-coding.mdc и frontend-testing.mdc — чат вместо загрузки фото и OCR, данные только через сервис агента;



frontend-linting.mdc — проверить, обновить пути;



.cursor/hooks/workspace-allowlist.txt — убрать ссылку на прошлый проект.



Новые правила:





agent-runtime.mdc (для src/agent/**, src/llm/**): LLM не пишет SQL; проверка по таксономии; состояние в коде; ограничение шагов; парность вызова инструмента и результата; трассировка; запрет хардкода промптов в коде;



scraping.mdc (для src/ingest/**): robots.txt, ограничение частоты, кэш сырого HTML, без обхода антибот-защиты и прокси, разбор отделён от загрузки.



Отключить (перенести в .trash/): pptx-presentation.mdc.



Отдельно: хук workspace-boundary.py ложно срабатывает на перенаправление <$f в shell; предложу правку в черновиках.

Риски





Regard может закрыть доступ или поменять вёрстку; на этот случай есть запасной датасет docyx через тот же интерфейс импорта.



У разных провайдеров по-разному работает вызов инструментов. Выбираем модель по результатам оценки, адрес base_url и модель меняются в YAML.



На SQLite фильтр по нескольким атрибутам EAV — это N соединений таблицы с собой. Для 1000 товаров это не проблема; если появится JSONB, это будет отдельная задача.