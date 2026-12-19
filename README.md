## Сборка и запуск проекта

### Команды для Linux и WSL 2

Клонирование репозитория и создание файла конфигурации:

```bash
git clone https://github.com/ArtYou23/Data-Base-coursework.git
cd Data-Base-coursework
cp .env.example .env
```

В файле `.env` необходимо указать собственный пароль:

```env
POSTGRES_PASSWORD=your_password
```

Запуск базы данных и API:

```bash
docker compose up -d --build --wait
```

Compose запускает API после прохождения проверки готовности PostgreSQL.
Swagger доступен по адресу `http://127.0.0.1:8000/docs`, а PostgreSQL —
по адресу `127.0.0.1:5433` с хоста. Внутри Docker API использует `db:5432`.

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

Запуск и при необходимости пересборка контейнеров:

```bash
docker compose up -d --build --wait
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

При запуске через Docker Compose отдельное виртуальное окружение и ручной
запуск Uvicorn не требуются. Следующие шаги описывают локальный запуск API.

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
docker compose stop api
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

В контейнере API:

```bash
docker compose up -d --build --wait
docker compose exec -T api python -m pytest tests/app/ -v
```

Локально:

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
