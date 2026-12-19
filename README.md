## Сборка и запуск проекта

### Команды для Linux и WSL 2

Клонирование репозитория и создание файла конфигурации:

```bash
git clone https://github.com/ArtYou23/Data-Base-coursework.git
cd Data-Base-coursework
cp .env.example .env
```

В файле `.env` необходимо указать пароли владельца БД и приложения:

```env
POSTGRES_PASSWORD=your_postgres_password
APP_DB_PASSWORD=your_app_password
```

### Роли PostgreSQL

| Роль | Назначение |
|---|---|
| `postgres` | Администрирование и инициализация БД |
| `coworking_app` | Работа API с ограниченными правами |

Проверка прав приложения:

```bash
python -m pytest tests/app/test_permissions.py -v
```

Запуск контейнера:

```bash
docker compose up -d --wait db
```

### Аналитические отчёты

При чистой инициализации PostgreSQL представления и индексы создаются
в `coworking` и `coworking_test` после настройки ролей. Для существующего тома
с уже настроенными ролями запустите тот же скрипт от владельца БД:

```bash
docker compose exec -T db psql -U postgres -d coworking -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/06_init_analytics.sql
```

Маршруты API принимают необязательный `branch_id`.

| Маршрут | Период и отчёт |
|---|---|
| GET `/reports/occupancy` | `date_from`, `date_to` с часовым поясом, занятые подтверждёнными и завершёнными бронями часы и доля общего времени периода |
| GET `/reports/room-bookings` | `date_from`, `date_to` с часовым поясом, число броней без отмен по времени начала |
| GET `/reports/bookings` | Помесячная статистика статусов и отмен; `date_from`, `date_to` — первые дни месяцев |
| GET `/reports/cash-flow` | Материализованный помесячный отчёт о списаниях и возвратах; `date_from`, `date_to` — первые дни месяцев |

Верхняя граница периода исключительная. Для загрузки помещений при
отсутствии дат используются ближайшие 168 часов; если указана только
одна граница, вторая вычисляется через 168 часов. Денежный отчёт хранит
результаты за текущий и пять предыдущих месяцев по состоянию последнего
обновления. После изменения платежей владелец БД обновляет его командой:

```bash
docker compose exec -T db psql -U postgres -d coworking -c "REFRESH MATERIALIZED VIEW CONCURRENTLY public.mv_branch_cash_monthly;"
```

### Применение миграций

Миграции выполняются однократно в порядке их нумерации.

Для обновления старой схемы БД с переходом на составные первичные ключи:

```bash
docker compose exec -T db psql -U postgres -d coworking -v ON_ERROR_STOP=1 < database/migrations/001_composite_keys.sql
```

Если составные первичные ключи уже используются в таблицах
`room_equipment` и `booking_services`, выполнять эту миграцию не требуется.

### Подключение к базе данных

Для графического представления базы данных можно использовать DBeaver, pgAdmin 4 или расширение PostgreSQL для VS Code.

| Параметр | Значение |
|---|---|
| Server name | `127.0.0.1` |
| User name | `postgres` |
| Password | Пароль из `.env` |
| Database name | `coworking` |
| Port | `5433` |

## Команды для работы над проектом

Запуск и при необходимости пересоздание контейнера:

```bash
docker compose up -d --wait db
```

Остановка контейнера:

```bash
docker compose stop
```

Удаление контейнера с сохранением данных:

```bash
docker compose down
```

Удаление контейнера вместе с данными базы:

```bash
docker compose down -v
```

## Запуск API

Используемая версия Python — 3.12.

Все команды выполняются из корневой директории проекта.

### Первоначальная настройка

Создание и активация виртуального окружения:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```
Для деактивации виртуального окружения:

```bash
deactivate
```

Установка зависимостей:

```bash
python -m pip install -r requirements.txt
```

### Запуск приложения

Перед запуском приложения убедитесь, что контейнер PostgreSQL запущен.

```bash
docker compose up -d --wait db
source .venv/bin/activate
python -m uvicorn app.main:app --reload
```

### Доступ к API

Базовый адрес API: `http://127.0.0.1:8000`

| Адрес | Назначение |
|---|---|
| http://127.0.0.1:8000/ | Перенаправление на Swagger UI |
| http://127.0.0.1:8000/docs | Swagger UI |
| http://127.0.0.1:8000/redoc | ReDoc |
| http://127.0.0.1:8000/openapi.json | Спецификация OpenAPI |

### Реализованные эндпоинты

#### Состояние системы

| Метод | Маршрут | Назначение |
|---|---|---|
| GET | `/health` | Проверка работоспособности API |
| GET | `/health/db` | Проверка подключения к БД |

#### Филиалы (branches)

| Метод | Маршрут | Назначение |
|---|---|---|
| POST | `/branches` | Создание филиала |
| GET | `/branches` | Получение списка филиалов |
| GET | `/branches/{branch_id}` | Получение филиала по ID |
| PATCH | `/branches/{branch_id}` | Частичное обновление филиала |
| DELETE | `/branches/{branch_id}` | Удаление филиала |


## Тестирование приложения

Для автоматизированного тестирования используются `pytest` и `TestClient`.

При первоначальной инициализации PostgreSQL автоматически создаются две базы данных:

- `coworking` — основная база данных.
- `coworking_test` — база данных для автоматизированного тестирования.

### Запуск тестов

```bash
docker compose up -d --wait db
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest tests/app/ -v
```

### Запуск отдельных групп тестов

| Команда | Назначение |
|---|---|
| `python -m pytest tests/app/test_health.py -v` | Проверка работоспособности API и подключения к БД |
| `python -m pytest tests/app/test_branches.py -v` | Проверка CRUD филиалов |

Переключение на тестовую базу данных выполняется автоматически.
Отдельный запуск Uvicorn не требуется.

> Скрипты инициализации выполняются только при первом запуске PostgreSQL
> с пустым томом данных. Для существующих баз изменения схемы применяются
> через соответствующие миграции.
