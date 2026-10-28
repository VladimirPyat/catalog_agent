# Развёртывание на сервере

Как поднять публичное демо чата на сервере `193.228.139.99` в Docker за обратным прокси Caddy и обновлять его кнопкой «Deploy» в GitHub Actions. Локальный запуск без Docker — [quickstart.md](quickstart.md); смысл настроек — [configuration_guide.md](configuration_guide.md).

## 1. Что получится

```text
Интернет ──HTTP :80 (позже HTTPS :443)──► caddy ──► app:8080 (uvicorn, 1 процесс)
                                                     ├─ catalog.db внутри образа (собран из CSV)
                                                     └─ том traces → /app/data/traces
```

- `compose.yaml` поднимает два контейнера: `caddy` (единственный, кто слушает порты хоста 80/443) и `app` (порт 8080 наружу не открыт).
- Образ `app` при сборке сам создаёт `catalog.db` из `data/catalog_ready/*.csv` (они в git); БД на сервер копировать не нужно.
- Приложение работает в **одном** процессе: диалоги, таблицы «Открыть все …» и счётчики дневного лимита хранятся в памяти. Любой перезапуск или обновление сбрасывает все три (пользователи начинают диалог заново, лимит на сегодня обнуляется).
- Прод-настройки — `config/web.prod.yaml` (лимит 20 запросов в сутки на IP, счётчик в шапке, без панели трассировки, `/docs` и JSON API). Секреты — только файл `.env` на сервере.
- Другие контейнеры на сервере, занимающие порты 8000 и 8888, не мешают: демо использует только 80 и 443.

## 2. Требования к серверу

1. Docker уже установлен. Проверьте плагин Compose:

   ```bash
   docker compose version
   ```

   Если команда не найдена — установите плагин `docker-compose-plugin`. Когда Docker поставлен из официального репозитория Docker (Debian/Ubuntu):

   ```bash
   sudo apt-get update
   sudo apt-get install docker-compose-plugin
   docker compose version
   ```

   Если пакет не находится (Docker ставился из пакетов дистрибутива), подключите репозиторий Docker по инструкции для вашего дистрибутива: <https://docs.docker.com/engine/install/> и <https://docs.docker.com/compose/install/linux/>.

2. Пользователь, под которым вы деплоите (и под которым будет заходить GitHub Actions), должен запускать `docker` без `sudo`: `sudo usermod -aG docker <user>`, затем перелогиниться.

3. Файрвол: открыты входящие 22 (SSH), 80 и 443. Например, для `ufw`:

   ```bash
   sudo ufw allow 22/tcp
   sudo ufw allow 80/tcp
   sudo ufw allow 443/tcp
   sudo ufw status
   ```

4. Порты 80 и 443 на хосте должны быть свободны: `sudo ss -ltnp | grep -E ':(80|443)\b'` ничего не выводит. Если заняты другим сервисом — в `.env` можно задать `HTTP_PORT=8081` (и `HTTPS_PORT=8443`), но HTTPS через sslip.io (раздел 7) работает только на стандартных портах.

## 3. GitHub и клон на сервере (делаете вы)

1. Создайте пустой репозиторий на GitHub (лучше приватный) и отправьте туда проект с локальной машины:

   ```bash
   git remote add origin git@github.com:<you>/<repo>.git
   git push -u origin <ветка>
   ```

   Проверка: `git remote -v` показывает `origin`.

2. **Только для приватного репозитория.** Публичный репозиторий клонируется и обновляется по HTTPS без ключа (`git clone https://github.com/<you>/<repo>.git`) — этот шаг пропустите. Для приватного на сервере создайте ключ только для чтения репозитория (deploy key):

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/github_deploy -N "" -C "catalog-agent deploy key"
   cat ~/.ssh/github_deploy.pub
   ```

   Публичный ключ добавьте в GitHub: репозиторий → Settings → Deploy keys → Add deploy key (галочку «Allow write access» **не** ставить). Чтобы `git` на сервере использовал этот ключ, добавьте в `~/.ssh/config`:

   ```text
   Host github.com
       IdentityFile ~/.ssh/github_deploy
       IdentitiesOnly yes
   ```

3. Склонируйте репозиторий в каталог, который станет `DEPLOY_PATH` (например `/opt/catalog_agent` или `~/catalog_agent`):

   ```bash
   git clone git@github.com:<you>/<repo>.git ~/catalog_agent
   cd ~/catalog_agent && pwd   # этот абсолютный путь — DEPLOY_PATH
   ```

## 4. Файл `.env` на сервере

Подготовьте `.env` у себя локально по образцу `.env.example`. Обязательны только ключи провайдеров:

- `QWEN_API_KEY` — провайдер по умолчанию (qwen);
- `OPENAI_API_KEY` — контейнер при старте сначала проверяет openai и, если он отвечает, работает на нём;
- `SITE_ADDRESS` — пока оставьте пустым (`SITE_ADDRESS=`): сайт откроется по HTTP на IP.

Остальное заполнять не нужно:

- соль для лимита (`QUOTA_IP_SALT`) приложение генерирует само при каждом старте;
- провайдер: в `compose.yaml` задано `LLM_PREFER_PROVIDER=openai` — при старте проверяется openai, при неудаче остаётся qwen. `LLM_PREFER_PROVIDER` в `.env` нужен, только чтобы проверять другого провайдера (имя из `config/llm/providers.yaml`) или отключить проверку пустым значением `LLM_PREFER_PROVIDER=`;
- `WEB_CONFIG_PATH` уже задан в `compose.yaml` (`config/web.prod.yaml`);
- `DATABASE_URL` оставьте как в образце (`sqlite:///data/db/catalog.db`) или удалите строку — путь к БД внутри образа задан в `Dockerfile`.

Скопируйте файл по SSH в корень клона на сервере, рядом с `compose.yaml`, и закройте доступ для других пользователей:

```bash
scp .env <user>@193.228.139.99:<DEPLOY_PATH>/.env
ssh <user>@193.228.139.99 "chmod 600 <DEPLOY_PATH>/.env"
```

Как это работает: `docker compose` читает `.env` из каталога с `compose.yaml` (строка `env_file: .env`) и передаёт значения в контейнер `app` как переменные окружения; оттуда же берутся `SITE_ADDRESS` и порты для Caddy. В образ `.env` не попадает (`.dockerignore`), в git тоже (`.gitignore`), поэтому `git pull` и кнопка «Deploy» его не трогают.

После любой правки `.env` выполните на сервере `docker compose up -d` — он пересоздаст контейнеры с новыми переменными. `docker compose restart` переменные **не** перечитывает.

## 5. Первый запуск (HTTP)

На сервере, в каталоге клона:

```bash
docker compose up -d --build     # первая сборка — несколько минут
docker compose ps                # app: running (healthy), caddy: running
docker compose logs -f app       # Ctrl+C — выйти из просмотра
```

В логе `app` ищите:

- `entrypoint: using provider openai` — openai доступен, работаем на нём; или `entrypoint: provider openai unavailable, staying on config default` — работаем на qwen;
- `llm task=classify provider=… model=… source=env|yaml` — какой провайдер и модель реально выбраны;
- `quota salt: generated` и `chat app ready …` — приложение готово.

Откройте <http://193.228.139.99/>. В шапке должно быть «Осталось запросов сегодня: 20 из 20»; после первого поиска — 19.

## 6. Обновление

**Вручную** (на сервере, в каталоге клона):

```bash
git pull --ff-only && docker compose up -d --build
```

**Кнопкой «Deploy»** в GitHub Actions (`.github/workflows/deploy.yml`): workflow заходит на сервер по SSH, делает то же самое и ждёт, пока `/health` ответит.

1. Сделайте отдельный ключ, с которым GitHub Actions будет входить на сервер (на своей машине):

   ```bash
   ssh-keygen -t ed25519 -f deploy_actions -N "" -C "github actions deploy"
   ```

   Публичную часть (`deploy_actions.pub`) допишите на сервере в `~/.ssh/authorized_keys` пользователя деплоя (проще всего: `ssh-copy-id -i deploy_actions.pub <user>@193.228.139.99`).

   **Вариант проще — сгенерировать прямо на сервере**, под пользователем деплоя (тем, что в группе `docker`):

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/deploy_actions -N "" -C "github actions deploy"
   cat ~/.ssh/deploy_actions.pub >> ~/.ssh/authorized_keys
   cat ~/.ssh/deploy_actions     # целиком, с BEGIN/END — в секрет DEPLOY_SSH_KEY
   ```

   После сохранения секрета уберите приватный файл с сервера (`mkdir -p ~/.trash && mv ~/.ssh/deploy_actions ~/.trash/`): ключ для входа на этот же сервер хранить на нём незачем.

2. В репозитории: Settings → Secrets and variables → Actions → New repository secret:

   | Секрет | Значение |
   |---|---|
   | `DEPLOY_HOST` | `193.228.139.99` |
   | `DEPLOY_USER` | пользователь деплоя на сервере (в группе `docker`) |
   | `DEPLOY_SSH_KEY` | содержимое приватного файла `deploy_actions` целиком |
   | `DEPLOY_KNOWN_HOSTS` | вывод `ssh-keyscan 193.228.139.99` (закрепляет ключ сервера) |
   | `DEPLOY_PATH` | абсолютный путь клона на сервере (раздел 3) |

   Ключей API в GitHub нет — они только в `.env` на сервере. После сохранения секретов удалите локальные файлы `deploy_actions*`.

3. Запуск: вкладка Actions → Deploy → Run workflow (выбрать ветку) → Run workflow.

4. Как читать лог: откройте запуск → job `deploy` → шаг «Deploy». Видны вывод `git pull`, сборка образа и строка `deploy: app is healthy` при успехе. При неудаче в конце — `deploy: app did not become healthy` и последние 80 строк лога `app`. Ошибка на шаге SSH (`Permission denied`, `Host key verification failed`) — проверьте `DEPLOY_SSH_KEY`, `authorized_keys` и `DEPLOY_KNOWN_HOSTS`.

## 7. HTTPS через sslip.io (позже)

Домена нет, поэтому используется бесплатное имя `193-228-139-99.sslip.io` (оно всегда указывает на `193.228.139.99`); Caddy сам получит сертификат Let's Encrypt.

1. В `.env` на сервере: `SITE_ADDRESS=193-228-139-99.sslip.io`, затем `docker compose up -d`.
2. Проверьте: `docker compose logs caddy` — сертификат получен (`certificate obtained successfully`); в браузере открывается <https://193-228-139-99.sslip.io/> с замком; `http://` перенаправляет на `https://`. Старый адрес `http://193.228.139.99/` после этого не обслуживается.
3. Только когда HTTPS работает: в `config/web.prod.yaml` поставьте `cookie_secure: true`, закоммитьте, отправьте в GitHub и обновите сервер (раздел 6). Если включить раньше, браузер не вернёт cookie по HTTP и диалог будет сбрасываться после каждого сообщения.
4. По желанию, через несколько дней стабильной работы — HSTS: в `Caddyfile` в блок `header` добавить строку `Strict-Transport-Security "max-age=31536000"` (через git + обновление). Отменить HSTS у уже зашедших браузеров быстро нельзя, поэтому не включайте его, пока не уверены в HTTPS.

## 8. Настройки прода

- `config/web.prod.yaml` — лимит запросов (`daily_requests_per_ip`), счётчик в шапке (`show_quota_counter`), панель трассировки (`show_trace_panel`), JSON API (`json_api_enabled`), страницы `/docs` (`openapi_enabled`), `cookie_secure`. Меняется **только через git** (правка → commit → push → «Deploy»): отслеживаемые файлы на сервере не редактируйте, иначе `git pull --ff-only` откажет.
- Модель: `default_model` нужного провайдера в `config/llm/providers.yaml` — тоже через git. Сейчас у openai это `gpt-4.1` (по eval точнее `gpt-4.1-mini` и не медленнее); локально без `LLM_PROVIDER` работает qwen с `qwen-flash`.
- Провайдер: по умолчанию openai с откатом на qwen (задано в `compose.yaml`). Другой провайдер — `LLM_PREFER_PROVIDER=<имя>` в `.env` + `docker compose up -d`; ключ этого провайдера тоже должен быть в `.env`.
- Уровень логов — `LOG_LEVEL` в `.env` (по умолчанию `INFO`) + `docker compose up -d`.

## 9. Трассы и логи

- Логи приложения: `docker compose logs app` (последние: `--tail=200`, в реальном времени: `-f`). Docker хранит до 5 файлов по 10 МБ на контейнер.
- Трассы ходов агента лежат в томе `traces` и переживают обновления. Скопировать к себе на сервер: `docker compose cp app:/app/data/traces ./traces_copy`.
- Очистка старых трасс пока вручную; скрипт ротации — позже (не входит в этап).

## 10. Частые проблемы

- **Контейнер `app` перезапускается, в логе «Не удалось создать LLM-клиенты…»** — нет `QWEN_API_KEY` в `.env`, а openai при старте недоступен (или проверка отключена). Добавьте ключ и выполните `docker compose up -d`.
- **В логе `provider openai unavailable, staying on config default`** — нет или неверный `OPENAI_API_KEY`, либо openai не отвечает; чат работает на qwen. Причина — в строке `probe provider=openai … fail: …` чуть выше.
- **`git pull --ff-only` не fast-forward** — на сервере правили отслеживаемые файлы. Посмотрите `git status`, верните их (`git checkout -- <файл>`) и повторите; настройки меняйте через git (раздел 8).
- **`caddy` не стартует, `address already in use`** — порт 80/443 занят другим сервисом (раздел 2, пункт 4).
- **`traces dir is not writable`** — том `traces` создан с чужими правами; удалите его (`docker compose down`, затем `docker volume ls` / `docker volume rm <проект>_traces`) и запустите снова (старые трассы пропадут).
- **Лимит закончился у вас самих при проверке** — счётчики в памяти: `docker compose restart app` их обнуляет.
