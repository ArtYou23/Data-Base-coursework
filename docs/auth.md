# Авторизация и управление пользователями

## Конфигурация

В локальном файле `.env`:

- `JWT_SECRET_KEY` — случайный секрет длиной не менее 32 байт (рекомендуется
  сгенерировать `secrets.token_urlsafe(48)`; его нельзя коммитить).
- `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` — время жизни access-токена, по умолчанию 30 минут.

Приложение использует существующий `get_connection()`, PostgreSQL-роль
`coworking_app` и таблицу `users`. Новых таблиц или миграций не требуется.
Для контейнера API необходимо передать обе переменные из .env через Compose;
реальный секрет не включается в Dockerfile или образ.

## Маршруты и формат

| Метод | Маршрут | Доступ |
|---|---|---|
| POST | /auth/register | Публичный; JSON: full_name, email, password; пароль 12–128 символов |
| POST | /auth/login | Публичный; x-www-form-urlencoded: username (email), password |
| GET | /auth/me | Активный авторизованный пользователь |
| GET | /users | admin, manager; search, role, is_active, sort_by, order, limit, offset |
| GET | /users/{user_id} | Собственный профиль или admin/manager |
| PATCH | /users/{user_id} | Свои full_name/email; admin может изменять чужие full_name/email/role |
| PATCH | /users/{user_id}/deactivate | Только admin, кроме собственной учётной записи |

Регистрация всегда выдаёт роль client и is_active=true. Поля role, is_active,
password_hash во входной схеме регистрации запрещены. Нельзя самому поменять
свою роль; менеджер не изменяет чужие аккаунты. Пароль в PATCH не принимается,
смена пароля и восстановление пароля — отдельные сценарии вне данного задания.

Логин возвращает access_token и token_type=bearer. JWT содержит только ID
пользователя, служебные данные (issuer, audience, type, iat, exp), а не роль
или хеш. Проверка подписи с фиксированным HS256 и проверка срока действия
выполняются при каждом защищённом запросе. Роль и is_active читаются из БД.
Деактивация запрещает использование уже выданных токенов.

## Swagger

1. POST /auth/register: создать пользователя.
2. Нажать Authorize и ввести email в username и пароль в password.
3. GET /auth/me: проверить текущую учётную запись.

Для первого администратора зарегистрируйте свой аккаунт и **от имени владельца
БД** в нужной базе назначьте роль (замените email на свой):

```sql
UPDATE users SET role = 'admin'
WHERE email = 'your-email@example.com';
```

У открытой регистрации нет способа получить роль admin. Не используйте реальные
пароли в демонстрационных данных, скриншотах или командах на защите.

## Интеграция с другими CRUD

```python
from fastapi import Depends
from app.dependencies import get_current_user, require_roles, get_current_user_id

# В аргументах маршрутов:
# user = Depends(get_current_user)
# user = Depends(require_roles("admin", "manager"))
# user_id = Depends(get_current_user_id)
```

get_current_user и require_roles возвращают словарь с публичными полями
пользователя (например, user["id"], user["role"]).

**Важно для Влада:** в app/routers/bookings.py на момент разработки был
временный get_current_user_id(), возвращавший 401. Заменить только его
определение на импорт `from app.dependencies import get_current_user_id`,
оставив CurrentUserId и экспорт имени, чтобы сохранить существующие
dependency_overrides в tests/app/conftest.py. Остальные CRUD-маршруты
не изменялись. Нужные require_roles и проверки владения ресурсами необходимо
подключить при интеграции. После этого актуализировать фикстуры CRUD-тестов,
которые раньше не передавали токены.

## Тесты

```powershell
python -m pytest tests/app/test_auth.py tests/app/test_users.py -v
```

Тесты используют существующую фикстуру client и только coworking_test,
ограниченную роль coworking_app, отдельный тестовый JWT-ключ и транзакции
с откатом. Существующие тесты бронирований не менялись.

## Границы реализации

Решение рассчитано на учебный проект/локальный запуск. Для публичного
развёртывания необходимо HTTPS, ограничение частоты попыток входа, отдельный
процесс восстановления/смены пароля и продуманная процедура ротации секретов.
JWT не имеет refresh-токена или серверного списка отозванных токенов.
