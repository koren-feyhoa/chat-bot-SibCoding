# Словарь базы бронирований

PostgreSQL 18.1. Все первичные ключи обязательны. Для UUID по умолчанию используется gen_random_uuid(). Для времени выбран timestamptz, чтобы сравнивать моменты независимо от часового пояса клиента. Внешние строковые идентификаторы и описания имеют тип text без произвольного ограничения длины. bigint вмещает идентификаторы мессенджеров. ENUM проверяет конечные множества значений. Таблица accounts с numeric(12,2) используется отдельно для учебных опытов.

## spaces

| Столбец | Тип | Описание | Ограничения |
|---|---|---|---|
| id | uuid | Идентификатор помещения | PK |
| name | text | Название аудитории | обяз. |
| google_calendar_id | text | Календарь аудитории | обяз., UNIQUE |

## users

| Столбец | Тип | Описание | Ограничения |
|---|---|---|---|
| id | uuid | Учётная запись | PK |
| platform | messenger | tg — Telegram, max — MAX | обяз., уникален в паре с platform_user_id |
| platform_user_id | bigint | Числовой ID в мессенджере | обяз., уникален в паре с platform |
| fullname | text | Отображаемое имя | обяз. |
| role | user_role | client — клиент, admin — администратор | обяз., по умолчанию client |
| space_id | uuid | Назначенное помещение | FK → spaces, RESTRICT; обязателен для admin |

## bookings

| Столбец | Тип | Описание | Ограничения |
|---|---|---|---|
| id | uuid | Номер заявки | PK |
| user_id | uuid | Автор заявки | обяз., FK → users, RESTRICT |
| space_id | uuid | Бронируемая аудитория | обяз., FK → spaces, RESTRICT |
| start_time | timestamptz | Начало интервала | обяз., входит в интервал |
| end_time | timestamptz | Конец интервала | обяз., строго позже начала, граница исключена |
| description | text | Цель встречи | обяз. |
| status | booking_status | pending — ожидает; approved — одобрена; rejected — отклонена; cancelled — отменена | обяз., по умолчанию pending |
| reject_reason | text | Причина отказа | непустая при rejected |
| calendar_event_id | text | ID события Google Calendar | непустой при approved |
| created_at | timestamptz | Время создания | обяз., now() |

## admin_logs

| Столбец | Тип | Описание | Ограничения |
|---|---|---|---|
| id | uuid | Идентификатор записи | PK |
| admin_id | uuid | Автор действия | обяз., FK → users, RESTRICT |
| action | text | Тип действия | обяз. |
| details | text | Подробности действия | обяз. |
| created_at | timestamptz | Время записи | обяз., now() |

## booking_notifications

| Столбец | Тип | Описание | Ограничения |
|---|---|---|---|
| id | uuid | Идентификатор уведомления | PK |
| booking_id | uuid | Связанная заявка | обяз., FK → bookings, CASCADE |
| message | text | Текст для уведомления | обяз., непустой после btrim |
| created_at | timestamptz | Время формирования | обяз., now() |

## schema_migrations

| Столбец | Тип | Описание | Ограничения |
|---|---|---|---|
| version | text | Имя применённой миграции | PK |
| applied_at | timestamptz | Время применения | обяз., now() |

## Связи и индексы

RESTRICT сохраняет заявки и историю при попытке удалить помещение или пользователя. CASCADE удаляет подчинённые уведомления вместе с заявкой. Ограничение EXCLUDE запрещает пересечение полуоткрытых интервалов одобренных броней в одной аудитории, в том числе при конкурентной записи. Для одинакового UUID сравниваются одноточечные диапазоны UUID.

| Индекс | Запрос |
|---|---|
| users_space_idx | Получить пользователей назначенной аудитории |
| bookings_user_idx | Найти заявки пользователя |
| bookings_space_time_idx | Выбрать брони помещения в порядке начала |
| admin_logs_admin_time_idx | Получить историю действий администратора за период |
| notifications_booking_idx | Найти уведомления по заявке |

## accounts

| Поле | Тип и ограничения | Назначение |
|---|---|---|
| `id` | `bigint PRIMARY KEY` | Фиксированный числовой идентификатор учебного счёта. |
| `balance` | `numeric(12,2) NOT NULL CHECK (balance >= 0)` | Точный остаток с двумя десятичными знаками. Ограничение запрещает овердрафт. |

Учебные счета 1 и 2 имеют начальные остатки 1000.00 и 500.00 соответственно. Связей с бронированиями нет.

### Дополнение модуля 7 — webhook_outbox
| Столбец | Тип | Описание | Ограничения |
|---|---|---|---|
| id | UUID | Стабильный ID события | PK, DEFAULT gen_random_uuid() |
| notification_id | UUID | Уведомление | FK, NOT NULL, CASCADE |
| recipient_id | UUID | Получатель | FK users, NOT NULL, RESTRICT |
| event_type | TEXT | booking.created / booking.status_changed | NOT NULL, CHECK |
| delivered_at | TIMESTAMPTZ | Время подтверждённой доставки | NULL до HTTP 2xx |

Уникальность пары notification_id, recipient_id исключает повторную постановку одного уведомления одному получателю.
