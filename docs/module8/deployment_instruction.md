# Модуль 8. Запуск приложения в контейнерах

## Что запускается

Учебный REST API из `main` (Flask + Waitress) и PostgreSQL. Telegram/MAX и Google Calendar не запускаются и не требуют действующих токенов. Это стенд API бронирования, а не публикация бота в мессенджерах.

`db` хранит данные в именованном томе `postgres_data`. `migrate` ждёт готовности БД и применяет существующий `migrate.sql` (001–004). Миграции учитываются в `schema_migrations`, повторный запуск безопасен. `app` стартует после успешной миграции. Проверка здоровья API действительно обращается к БД через `/spaces`.

Требования: Git, Docker Engine с Compose v2 либо Docker Desktop в режиме Linux containers; для внешнего smoke-теста Python 3.11+. На Windows Docker Desktop требует доступную виртуализацию/WSL2. Команды выполнять в корне клонированного репозитория.

## Первый запуск (PowerShell)

```powershell
git clone https://github.com/koren-feyhoa/chat-bot-SibCoding.git
cd chat-bot-SibCoding
# Пока PR модуля 8 не слит:
git switch chore/module8-containers
Copy-Item .env.example .env
```

В `.env` заполнить `POSTGRES_PASSWORD`, `API_ADMIN_KEY`, `API_READ_KEY` разными случайными значениями. Удобный способ генерации одного значения:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Запустить эту команду трижды. Не использовать реальные пароли/токены ботов. Пароль БД задавать в hex без специальных символов URL. `POSTGRES_USER` и `POSTGRES_DB` по умолчанию `sibcoding`; `APP_PORT=8000`, `APP_ENV=production`. Ключи API не должны совпадать. `APP_ENV` — метка окружения; сервер всегда Waitress, debug не включается. Compose самостоятельно собирает внутренний `SIBCODING_DATABASE_URL` с адресом `db:5432`; значение для локального запуска из шаблона в контейнер не передаётся. `GOOGLE_CALENDAR_ID` этому API не нужен.

```powershell
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 180
docker compose ps --all
docker compose logs --tail=50 app migrate
```

Ожидается: `db` и `app` healthy, `migrate` exited с кодом 0. На хосте API доступен только на `http://127.0.0.1:8000`; БД наружу не публикуется. `/openapi.yaml` содержит контракт. `/docs` требует Swagger UI assets, которые в этот минимальный образ не включены; для проверки используйте API/контракт и smoke-тест ниже.

## Проверка ключевого сценария и тома

Скрипт не загружает `.env` автоматически. Ввести в текущей сессии два значения из своего `.env` (не публиковать терминал с этими командами):

```powershell
$env:API_ADMIN_KEY = 'ваш-ключ-администратора'
$env:API_READ_KEY = 'ваш-ключ-чтения'
python ops/container_smoke.py
docker compose down
docker compose up -d --wait --wait-timeout 180
python ops/container_smoke.py --verify
docker compose run --rm migrate
```

Для нестандартного порта передайте обоим вызовам `--base http://127.0.0.1:НОМЕР`. Smoke-тест проверяет 401 без ключа, 403 для записи ключом чтения, 422 для нулевого интервала, создание и чтение заявки, идемпотентный повтор. `--verify` сравнивает всю ранее созданную запись после пересоздания контейнеров. Файл состояния `tmp/module8/booking.json` локальный и игнорируется Git. Скрипт предназначен для отдельного учебного стенда и оставляет тестовую pending-заявку в БД.

`docker compose down` сохраняет том. **`docker compose down --volumes` удаляет данные стенда**; применять только для намеренного сброса учебной базы. При смене пароля в `.env` существующая БД автоматически пароль не меняет — менять через SQL либо пересоздать именно тестовый том.

## Повторный запуск из опубликованного образа

Указать в `.env` `APP_IMAGE=ghcr.io/koren-feyhoa/chat-bot-sibcoding:sha-ПОЛНЫЙ_SHA` из успешного job публикации. Для private package предварительно выполнить `docker login ghcr.io` с собственным токеном `read:packages` через `--password-stdin`. Затем:

```powershell
docker compose pull app db migrate
docker compose up -d --no-build --wait --wait-timeout 180
```

Необходим сам checkout репозитория: миграции монтируются из его файлов, в образ API они не входят.

## CI и секреты

Инструмент — GitHub Actions, поскольку репозиторий размещён на GitHub. Конфигурация `.github/workflows/module8.yml`:

1. Компиляция Python, Ruff format/check, Bandit, pytest с coverage, проверка OpenAPI.
2. Сборка Docker, запуск Compose, API smoke, повтор миграций, пересоздание контейнеров и проверка тома; приложение работает с UID 10001, read-only FS.
3. После успеха предыдущих этапов — публикация образа в GHCR с тегом SHA. PR получает интеграционные проверки и image-tar artifact; публикация выполняется при push в `main`/ветку модуля 8 или ручном запуске workflow.
4. Итоговый обязательный статус `Module 8 required checks` остаётся красным при ошибке любого обязательного этапа.

В Settings → Secrets and variables → Actions хранятся `MODULE8_DB_PASSWORD`, `MODULE8_API_ADMIN_KEY`, `MODULE8_API_READ_KEY`. Для GHCR используется краткоживущий встроенный `GITHUB_TOKEN` с `packages: write` только в job публикации. PR из fork не получает секретов и не сможет пройти обязательную интеграционную проверку без отдельного доверенного запуска; `pull_request_target` не используется.

Базовые образы закреплены точными версиями. Python-зависимости API имеют диапазоны из предыдущей работы: для побитовой воспроизводимости требуется отдельный lock-файл с транзитивными зависимостями и digest образов. Это ограничение не скрывается. Docker context допускает только явно перечисленные файлы: `.env`, Git, OAuth-файлы, логи и отчёты не передаются сборщику. Переменные окружения контейнера доступны администратору Docker — не предоставлять доступ к Docker недоверенным пользователям.

## Проверка на другом компьютере

Другой участник выполняет разделы первого запуска и smoke-теста без правок кода. Записать ОС, версии Docker/Compose, SHA и оба сообщения PASS. GitHub-hosted runner даёт независимую проверку на Linux, но не заменяет требуемую заданием проверку у другого участника команды.

## Источники

- [Docker: порядок запуска и healthcheck](https://docs.docker.com/compose/how-tos/startup-order/).
- [GitHub: публикация Docker images и GITHUB_TOKEN](https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images).


## Демонстрация отказа CI

Обычные запуски PR и push пропускают только намеренно падающий демонстрационный тест. Для проверки блокировки откройте Actions → Module 8 → Run workflow, выберите ветку и включите `demonstrate_failure`. В этом запуске pytest должен завершиться ошибкой, публикация образа не состоится, итоговый статус будет красным. Для обычной проверки оставьте параметр выключенным. Явный `shell: bash` включает обработку ошибок в конвейерах с `tee`, поэтому ошибка проверяемой команды больше не маскируется успешной записью лога.
