from fastapi import HTTPException
from psycopg import sql

from app.database import get_connection
from app.schemas.users import UserRegister, UserUpdate, UserRole


PUBLIC_FIELDS = sql.SQL("id, full_name, email, role, is_active, created_at")


def create_user(data: UserRegister, password_hash: str) -> dict:
    query = sql.SQL("""
        INSERT INTO public.users (full_name, email, password_hash, role, is_active)
        VALUES (%s, %s, %s, 'client', TRUE)
        RETURNING {}
    """).format(PUBLIC_FIELDS)
    with get_connection() as conn:
        return conn.execute(query, (data.full_name, data.email, password_hash)).fetchone()


def get_user_for_login(email: str) -> dict | None:
    # Единственная выборка, в которой нужен секретный хеш.
    with get_connection() as conn:
        return conn.execute("""
            SELECT id, password_hash, is_active
            FROM public.users
            WHERE lower(email) = %s
        """, (email.strip().lower(),)).fetchone()


def get_user_by_id(user_id: int) -> dict | None:
    query = sql.SQL("SELECT {} FROM public.users WHERE id = %s").format(PUBLIC_FIELDS)
    with get_connection() as conn:
        return conn.execute(query, (user_id,)).fetchone()


def get_users(
    *, search: str | None, role: UserRole | None, is_active: bool | None,
    sort_by: str, order: str, limit: int, offset: int,
) -> list[dict]:
    allowed_sort = {"id", "full_name", "email", "role", "created_at"}
    if sort_by not in allowed_sort or order not in {"asc", "desc"}:
        raise HTTPException(422, "Недопустимая сортировка")

    conditions = []
    params = []
    if search is not None:
        conditions.append(sql.SQL("(full_name ILIKE %s OR email ILIKE %s)"))
        params.extend([f"%{search}%", f"%{search}%"])
    if role is not None:
        conditions.append(sql.SQL("role = %s"))
        params.append(role)
    if is_active is not None:
        conditions.append(sql.SQL("is_active = %s"))
        params.append(is_active)

    query = sql.SQL("SELECT {} FROM public.users").format(PUBLIC_FIELDS)
    if conditions:
        query += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conditions)
    query += sql.SQL(" ORDER BY {} {}, id ASC LIMIT %s OFFSET %s").format(
        sql.Identifier(sort_by),
        sql.SQL("ASC") if order == "asc" else sql.SQL("DESC"),
    )
    params.extend([limit, offset])

    with get_connection() as conn:
        return conn.execute(query, params).fetchall()


def _lock_actor_and_target(conn, actor_id: int, user_id: int) -> tuple[dict, dict]:
    # Единый порядок блокировок препятствует встречной блокировке двух администраторов.
    rows = conn.execute("""
        SELECT id, role, is_active
        FROM public.users
        WHERE id IN (%s, %s)
        ORDER BY id
        FOR UPDATE
    """, (actor_id, user_id)).fetchall()
    by_id = {row["id"]: row for row in rows}
    actor = by_id.get(actor_id)
    if actor is None or not actor["is_active"]:
        raise HTTPException(401, "Необходима авторизация",
                            headers={"WWW-Authenticate": "Bearer"})
    # Сначала проверяем доступ, чтобы клиент не мог выяснить, существует ли чужой ID.
    if actor_id != user_id and actor["role"] != "admin":
        raise HTTPException(403, "Недостаточно прав")
    target = by_id.get(user_id)
    if target is None:
        raise HTTPException(404, "Пользователь не найден")
    return actor, target


def update_user(user_id: int, data: UserUpdate, actor_id: int) -> dict:
    values = data.model_dump(exclude_unset=True)
    with get_connection() as conn:
        actor, _ = _lock_actor_and_target(conn, actor_id, user_id)

        if "role" in values and (actor["role"] != "admin" or actor_id == user_id):
            raise HTTPException(403, "Нельзя самостоятельно изменять свою роль")

        # Имена столбцов берутся исключительно из UserUpdate.
        fields = sql.SQL(", ").join(
            sql.SQL("{} = %s").format(sql.Identifier(field)) for field in values
        )
        query = sql.SQL("""
            UPDATE public.users SET {} WHERE id = %s
            RETURNING {}
        """).format(fields, PUBLIC_FIELDS)
        return conn.execute(query, (*values.values(), user_id)).fetchone()


def deactivate_user(user_id: int, actor_id: int) -> dict:
    with get_connection() as conn:
        actor, _ = _lock_actor_and_target(conn, actor_id, user_id)
        if actor["role"] != "admin":
            raise HTTPException(403, "Недостаточно прав")
        if actor_id == user_id:
            raise HTTPException(403, "Нельзя деактивировать собственную учётную запись")
        query = sql.SQL("""
            UPDATE public.users SET is_active = FALSE WHERE id = %s
            RETURNING {}
        """).format(PUBLIC_FIELDS)
        return conn.execute(query, (user_id,)).fetchone()
