# Чат-бот бронирования СибКодинг

## Контейнерный стенд и CI (модуль 8)

REST API из практической №6 запускается вместе с PostgreSQL и автоматическими миграциями:

```powershell
Copy-Item .env.example .env
# Заполнить POSTGRES_PASSWORD и два разных API-ключа в .env.
docker compose up --build -d --wait --wait-timeout 180
docker compose ps --all
```

API: `http://127.0.0.1:8000`; БД хранит данные в именованном томе. Полная [инструкция запуска и проверки](docs/module8/deployment_instruction.md) включает smoke-тест и проверку сохранности заявки. Контейнерный стенд запускает REST API; подключение Telegram/MAX и Google Calendar в него не входит.

GitHub Actions ([workflow](.github/workflows/module8.yml)) выполняет компиляцию, Ruff, Bandit, pytest/coverage, проверку OpenAPI, сборку образа и интеграционные проверки Compose. После успеха публикует образ в GHCR при push в `main`/ветку модуля 8. Логи и образ сохраняются как artifacts. Обязательный статус для PR: `Module 8 required checks`. Секреты передаются из GitHub Actions Secrets; `.env` не коммитится и не включается в Docker context.

Ручные проверки Python после установки `requirements-dev.txt`, `requirements-api.txt` и `classroom_bot/requirements.txt`:

```powershell
python -m ruff format --check api.py container_server.py classroom_bot tests ops/container_smoke.py
python -m ruff check api.py container_server.py classroom_bot tests ops/container_smoke.py
python -m bandit -r api.py container_server.py classroom_bot
python -m pytest --cov=classroom_bot -q
```

Информационная система для бронирования пространства «СибКодинг» в ИКИТ СФУ студентами и сотрудниками. Telegram-бот проверяет занятость через Google Calendar, принимает заявки и предоставляет администратору функции согласования и отмены.

## Состояние и архитектура

Текущая версия — Python-бот с long polling, интеграцией Google Calendar, хранением заявок в JSON и списка администраторов в CSV. Основная логика находится в `classroom_bot/bot.py`. Вспомогательные модули выполняют проверку времени, отмену и журналирование административных действий.

Модули MAX уже присутствуют, но сценарий не завершён: просмотр занятости содержит заглушку, а продолжение бронирования не подключено к обработчику. Полный рабочий сценарий MAX требует доработки и проверки.

**Целевой вариант:** адаптеры Telegram/MAX → общее ядро Python/FastAPI → PostgreSQL и модуль Google Calendar. Эти компоненты описаны в C4 и ER как проект, а не как внедрённая архитектура. Подробнее: [текущее и целевое состояние](docs/architecture/README.md).

## Технологический стек

В текущем коде используются Python, python-telegram-bot 22.0, Google API Client, python-dotenv, pytz и maxbot 0.2.0. Полный список закреплён в [requirements.txt]. Django присутствует в зависимостях, но Django-приложение в проекте отсутствует. FastAPI и PostgreSQL относятся к целевому решению.

## Установка и запуск

Нужны Python 3.10+ и доступ к Telegram и Google Calendar API. Python 3.10+ указан с учётом Django 5.1.6 в текущем файле зависимостей. Установка и реальный запуск с внешними сервисами отдельно не проверялись.

```powershell
git clone https://github.com/koren-feyhoa/chat-bot-SibCoding.git
cd chat-bot-SibCoding/classroom_bot
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

На Linux/macOS используйте `.venv/bin/python` вместо `.venv\Scripts\python.exe`.

1. Создайте `classroom_bot/.env` вручную: готового `.env.example` в репозитории нет.
2. Укажите параметры из таблицы ниже.
3. Включите Google Calendar API для своего проекта Google и поместите собственный OAuth-файл `credentials.json` в `classroom_bot`.
4. Заполните `admin_users.csv`: Telegram ID каждого администратора в первой колонке, по одному на строку. Основная проверка `is_admin` читает этот файл.
5. Выполняйте запуск из `classroom_bot`, поскольку Google-учётные файлы читаются относительно рабочей папки.

| Переменная | Назначение |
| --- | --- |
| TELEGRAM_BOT_TOKEN | Токен Telegram-бота |
| GOOGLE_CALENDAR_ID | ID календаря бронирования |
| ADMIN_GROUP_ID | ID Telegram-группы для уведомлений администраторов |
| ADMIN_USER_ID | ID основного администратора для отдельных проверок текущей реализации; не заменяет CSV |
| MAX_BOT_TOKEN | Необязательный токен для модулей MAX |

```powershell
.venv\Scripts\python.exe bot.py
```

При первой авторизации Google откроется браузер; после выдачи доступа приложение сохранит `token.json`. Используйте собственные учётные данные и календарь с правом изменения событий.

Отдельная точка входа MAX — `max_bot.py`; запуск аналогичен `bot.py` и требует MAX_BOT_TOKEN. Она предназначена для разработки и проверки частично реализованного сценария. Одновременная запись двух процессов в общий JSON требует устранения риска потери данных.

## Структура проекта

```text
classroom_bot/            код ботов и зависимости
docs/
  bpmn/                  As-Is, To-Be, анализ и потоки данных
  architecture/          C4 Level 1 и Level 2
  data/                  ER, сущности и обоснование 3НФ
  requirements/          FR, NFR и Use Cases
  adr/                   архитектурные решения
  reports/               отчёт о практической работе
README.md
```

## Документация практической работы

Предлагаемый объём первого релиза и сценарий его приёмки: [границы версии 0.1.0](docs/requirements/first_release_scope.md). Документ по задаче #14 ожидает согласования команды и отделяет первый выпуск от полного целевого решения.

| Этап | Артефакты |
| --- | --- |
| 1 Анализ предметной области | [As-Is и узкие места](docs/bpmn/as_is_analysis.md), [схема As-Is](docs/bpmn/as_is.png) |
| 1 Целевой процесс | [To-Be, роли, автоматизация и потоки данных](docs/bpmn/to_be_description.md), [схема To-Be](docs/bpmn/to_be.png) |
| 1 Функциональные требования | [FR-01–FR-10](docs/requirements/functional.md), [Use Cases PNG](docs/requirements/use_cases.png), [PlantUML](docs/requirements/use_cases.puml) |
| 2 Контекст системы | [C4 Level 1 PNG](docs/architecture/context_diagram.png), [PlantUML](docs/architecture/context_diagram.puml) |
| 2 Основные компоненты | [C4 Level 2 PNG](docs/architecture/container_diagram.png), [PlantUML](docs/architecture/container_diagram.puml) |
| 2 Модель данных | [ER PNG](docs/data/er_diagram.png), [PlantUML](docs/data/er_diagram.puml), [сущности, ограничения и 3НФ](docs/data/model_description.md) |
| 3 Качество и решения | [NFR-01–NFR-13 и метрики](docs/requirements/non_functional.md), [ADR-001](docs/adr/001_architecture_style.md) |
| 4 Отчёт | [Практическая работа Word](docs/reports/architecture_report.docx) |

C4 и ER относятся к целевому состоянию. ADR пока предложен, метрики NFR являются проектными целями. Все диаграммы с описаниями, FR, NFR и ADR включены в отчёт. Процессы представлены в упрощённой дорожечной нотации; её использование вместо BPMN 2.0 требует согласования с преподавателем. Подробнее: [архитектура](docs/architecture/README.md).

## Проверки качества для практической работы №4

Из корня проекта в PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m ruff format --check classroom_bot tests
.\.venv\Scripts\python.exe -m ruff check classroom_bot tests
.\.venv\Scripts\python.exe -m bandit -r classroom_bot
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest --cov --cov-report=term-missing --cov-report=html --cov-report=json
.\.venv\Scripts\python.exe -m pre_commit install
.\.venv\Scripts\python.exe -m pre_commit run --all-files
```

Для применения форматирования используйте `ruff format classroom_bot tests`. После установки хука при каждом коммите проверяются добавленные в индекс Python-файлы. При ошибке исправьте код, при необходимости выполните форматирование, повторно добавьте файл через `git add` и создайте коммит. Конфигурация локальных хуков использует Windows-путь `.venv/Scripts/python.exe`.

Материалы этапа находятся в [описании окружения](docs/module4/environment_setup.md) и [отчёте проверок](docs/module4/quality_report.md).

Результаты тестирования описаны в [отчёте покрытия](docs/module4/test_coverage_report.md). HTML-отчёт создаётся в `docs/module4/coverage_html/index.html`. Покрытие измеряется для всего `classroom_bot`, включая непроверенные модули. Тесты используют вымышленные данные и подменяют внешние API.

Примеры применения ИИ, результаты проверки и ограничения приведены в [анализе использования ИИ](docs/module4/ai_usage_and_risks.md).

## Команда и задачи

| Участник | Роль | GitHub |
| --- | --- | --- |
| Кузнецова Карина | Руководитель | [koren-feyhoa](https://github.com/koren-feyhoa) |
| Шпильберг Натан | Разработчик, архитектор | [Natan-Raf](https://github.com/Natan-Raf) |
| Зарецкая Варвара | Аналитик | [vza1rets](https://github.com/vza1rets) |
| Войцехович Елена | Тестировщик | [evoj1](https://github.com/evoj1) |

В работе над проектом используется модель ветвления GitHub Flow
[Трекер задач](https://github.com/koren-feyhoa/chat-bot-SibCoding/issues).


## Авторизация Google после обновления практической №4

OAuth-токен хранится в локальном файле `classroom_bot/token.json`. Старый `token.pickle` не читается.
При первом запуске после обновления необходимо повторно авторизоваться в браузере с собственным `credentials.json`.
Файл JSON содержит секреты доступа и исключён из Git. Храните его с ограниченным доступом, как и исходный OAuth-файл.

## Практическая работа № 5. База бронирования

Для чистой учебной базы PostgreSQL из корня проекта выполните `psql -X -d sibcoding_lab -f migrate.sql`. Укажите свою базу вместо sibcoding_lab. Версии 001–003 создают таблицы, ограничения, индексы, функцию создания брони с уведомлением и учебные записи. Версия 004 добавляет счета для опытов по транзакциям. [Запуск отдельного экземпляра PostgreSQL и проверка приложения](docs/module5/postgresql_issue68.md). Для запрета двойной брони GiST сравнивает одноточечные диапазоны UUID помещений и полуоткрытые интервалы времени. Это позволяет одной брони начинаться ровно в момент окончания другой. При заданном SIBCODING_DATABASE_URL новые заявки создаются в PostgreSQL. GOOGLE_CALENDAR_ID должен соответствовать строке spaces. Без подключения сохраняется файловый режим. Существующие JSON-заявки продолжают читаться Telegram-ботом. Для PostgreSQL установите зависимости classroom_bot/requirements.txt. На Windows можно использовать системный libpq из bin PostgreSQL и PSYCOPG_IMPL=python.

[Миграции](migrations/) · [Выбор инструмента](docs/adr/002_migration_tool.md) · [Тест-план](docs/module5/test_plan.md) · [Результаты приёмки схемы](docs/module5/booking_qa_results.md) · [Восстановление базы бронирований](docs/module5/booking_restore.md)

[Словарь данных](docs/module5/data-dictionary.md) · [Регламент копирования](docs/module5/backup_instructions.md) · [Проверка расписания и разностного восстановления](docs/module5/backup_check.md) · [Итоговый отчёт PDF](docs/module5/practical_work_5_report.pdf)

## API

[Спецификация OpenAPI 3.0.3](docs/api/openapi.yaml) · [ADR 005](docs/adr/005_api_style.md) · [Журнал версий](docs/api/changelog.md) · [Коллекция Postman](tests/api/collection.json) · [Результаты](tests/api/results.md) · [Отчёт Word](docs/module6/practical_work_6_report.docx)

Сервис слушает http://127.0.0.1:8000, документация открывается по адресу http://127.0.0.1:8000/docs. Макет Prism доступен на http://127.0.0.1:4010. Используйте отдельную учебную базу PostgreSQL с тестовыми записями. В корне проекта выполните команды PowerShell, указав свой сервер и пользователя через переменные PGHOST, PGPORT и PGUSER. Для пароля используйте pgpass.conf.

```powershell
python -m pip install -r requirements-api.txt
npm install --no-save --package-lock=false swagger-ui-dist@5.36.0 @stoplight/prism-cli@5.15.11 newman@6.2.3
createdb sibcoding_pr6
psql -X -d sibcoding_pr6 -f migrate.sql
python -m openapi_spec_validator docs/api/openapi.yaml
$env:SIBCODING_DATABASE_URL = 'dbname=sibcoding_pr6'
$env:API_ADMIN_KEY = [guid]::NewGuid().ToString('N')
$env:API_READ_KEY = [guid]::NewGuid().ToString('N')
python api.py
```

Установите каталог bin PostgreSQL в PATH. Если используется системный libpq, до запуска задайте `$env:PSYCOPG_IMPL='python'`. Для повторного запуска те же параметры можно задать в локальном .env по образцу .env.example. Два разных ключа выдаёт администратор стенда по закрытому каналу. Ключ чтения даёт доступ ко всем выборкам, включая данные пользователей. Для записи требуется административный ключ. В Swagger UI вставьте ключ через Authorize. Другие команды выполняйте из отдельного терминала с теми же значениями переменных.

```powershell
npx prism mock docs/api/openapi.yaml -h 127.0.0.1 -p 4010
```

До запуска сервиса запрос GET /spaces с заголовком X-API-Key: mock-only на порту 4010 вернул 200 и массив аудиторий. Для проверки бизнес-правил используйте порт 8000.

### Примеры запросов

```powershell
$url = 'http://127.0.0.1:8000'
curl.exe "$url/spaces?limit=5&offset=0" -H "X-API-Key: $env:API_READ_KEY"
$key = [guid]::NewGuid()
$body = '{"user_id":"00000000-0000-0000-0000-000000000003","space_id":"00000000-0000-0000-0000-000000000001","start_time":"2027-01-15T10:00:00+07:00","end_time":"2027-01-15T11:00:00+07:00","description":"Workshop"}'
$booking = $body | curl.exe "$url/bookings" -H "X-API-Key: $env:API_ADMIN_KEY" -H "Idempotency-Key: $key" -H 'Content-Type: application/json' --data-binary '@-' | ConvertFrom-Json
curl.exe "$url/bookings/$($booking.id)" -H "X-API-Key: $env:API_READ_KEY"
'{"status":"rejected","reject_reason":"Room unavailable"}' | curl.exe -X PATCH "$url/bookings/$($booking.id)" -H "X-API-Key: $env:API_ADMIN_KEY" -H 'Content-Type: application/json' --data-binary '@-'
```

POST с тем же ключом и теми же полями возвращает существующую запись. Для новой операции создайте новый UUID. При одобрении передайте ID уже созданного события из календаря. Ответы об ошибке имеют тип application/problem+json.

### Запуск коллекции

Скопируйте tests/api/environment.example.json в tests/api/local.json и укажите baseUrl, adminKey и readKey своего стенда. Для Postman импортируйте оба файла и запустите коллекцию целиком. Для командной строки выполните `npx newman run tests/api/collection.json -e tests/api/local.json`. Запросы используют ID записей, созданных на предыдущих шагах. Проверка 409 использует календарь qa-room-a.invalid из миграции 003.
