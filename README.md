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

Запуск контейнера и проверка создания таблиц:

```bash
docker compose up -d --wait db
docker compose exec db psql -U postgres -d coworking -c '\dt'
```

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