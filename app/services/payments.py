from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from psycopg import sql

from app.database import get_connection

def _get_user(connection, user_id: int):
    user = connection.execute(
        """
        SELECT id, role
        FROM users
        WHERE id = %s AND is_active = TRUE
        """,
        (user_id,),
    ).fetchone()

    if user is None:
        raise HTTPException(
            status_code=403,
            detail="Пользователь недоступен",
        )

    return user


def _require_admin(user):
    if user["role"] != "admin":
        raise HTTPException(
            status_code=403,
            detail="Недостаточно прав",
        )


def _get_booking(connection, booking_id: int):
    booking = connection.execute(
        """
        SELECT
            id,
            user_id,
            room_id,
            tariff_rate_id,
            starts_at,
            ends_at,
            guest_count,
            status,
            base_hourly_price_at_booking,
            total_amount,
            created_at
        FROM bookings
        WHERE id = %s
        FOR UPDATE
        """,
        (booking_id,),
    ).fetchone()

    if booking is None:
        raise HTTPException(
            status_code=404,
            detail="Бронирование не найдено",
        )

    return booking


def _check_booking_access(user, booking):
    if user["role"] != "admin" and user["id"] != booking["user_id"]:
        raise HTTPException(
            status_code=403,
            detail="Нет доступа к бронированию",
        )

def confirm_payment(booking_id: int, user_id: int):
    with get_connection() as connection:
        user = _get_user(connection, user_id)
        _require_admin(user)

        booking = _get_booking(connection, booking_id)

        if booking["status"] == "pending":
            payment_deadline = (
                booking["created_at"] + timedelta(minutes=30)
            )

            if datetime.now(timezone.utc) > payment_deadline:
                raise HTTPException(
                    status_code=409,
                    detail="Истекло время подтверждения оплаты",
                )

        connection.execute(
            "SELECT confirm_booking_payment(%s)",
            (booking_id,),
        )

        return connection.execute(
            """
            SELECT
                id,
                booking_id,
                amount,
                operation_type,
                status,
                created_at
            FROM payments
            WHERE booking_id = %s
              AND operation_type = 'charge'
              AND status = 'succeeded'
            """,
            (booking_id,),
        ).fetchone()

def cancel_booking(booking_id: int, user_id: int):
    with get_connection() as connection:
        user = _get_user(connection, user_id)
        booking = _get_booking(connection, booking_id)

        _check_booking_access(user, booking)

        connection.execute(
            "SELECT cancel_booking(%s)",
            (booking_id,),
        )

        return _get_booking(connection, booking_id)

def complete_booking(booking_id: int, user_id: int):
    with get_connection() as connection:
        user = _get_user(connection, user_id)
        _require_admin(user)

        booking = _get_booking(connection, booking_id)

        if booking["status"] != "confirmed":
            raise HTTPException(
                status_code=409,
                detail="Завершить можно только подтверждённую бронь",
            )

        if booking["ends_at"] > datetime.now(timezone.utc):
            raise HTTPException(
                status_code=409,
                detail="Время аренды ещё не закончилось",
            )

        connection.execute(
            """
            UPDATE bookings
            SET status = 'completed'
            WHERE id = %s
            """,
            (booking_id,),
        )

        return _get_booking(connection, booking_id)

def get_payments(
    user_id: int,
    booking_id: int | None = None,
    operation_type: str | None = None,
    status: str | None = None,
    sort_by: str = "id",
    order: str = "asc",
    limit: int = 20,
    offset: int = 0,
):
    allowed_sort_fields = {
        "id",
        "amount",
        "created_at",
        "booking_id",
    }

    if sort_by not in allowed_sort_fields:
        raise HTTPException(
            status_code=422,
            detail="Недопустимое поле сортировки",
        )

    if order not in {"asc", "desc"}:
        raise HTTPException(
            status_code=422,
            detail="Недопустимое направление сортировки",
        )

    with get_connection() as connection:
        user = _get_user(connection, user_id)

        conditions = []
        params = []

        if user["role"] != "admin":
            conditions.append(sql.SQL("b.user_id = %s"))
            params.append(user_id)

        if booking_id is not None:
            conditions.append(sql.SQL("p.booking_id = %s"))
            params.append(booking_id)

        if operation_type is not None:
            conditions.append(sql.SQL("p.operation_type = %s"))
            params.append(operation_type)

        if status is not None:
            conditions.append(sql.SQL("p.status = %s"))
            params.append(status)

        query = sql.SQL(
            """
            SELECT
                p.id,
                p.booking_id,
                p.amount,
                p.operation_type,
                p.status,
                p.created_at
            FROM payments AS p
            JOIN bookings AS b ON b.id = p.booking_id
            """
        )

        if conditions:
            query += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(
                conditions
            )

        query += sql.SQL(
            " ORDER BY p.{} {}, p.id ASC LIMIT %s OFFSET %s"
        ).format(
            sql.Identifier(sort_by),
            sql.SQL(order.upper()),
        )

        params.extend([limit, offset])

        return connection.execute(query, params).fetchall()

def get_payment_by_id(payment_id: int, user_id: int):
    with get_connection() as connection:
        user = _get_user(connection, user_id)

        payment = connection.execute(
            """
            SELECT
                p.id,
                p.booking_id,
                p.amount,
                p.operation_type,
                p.status,
                p.created_at,
                b.user_id
            FROM payments AS p
            JOIN bookings AS b ON b.id = p.booking_id
            WHERE p.id = %s
            """,
            (payment_id,),
        ).fetchone()

        if payment is None:
            raise HTTPException(
                status_code=404,
                detail="Платёж не найден",
            )

        _check_booking_access(user, payment)

        return payment

def get_booking_payments(booking_id: int, user_id: int):
    with get_connection() as connection:
        user = _get_user(connection, user_id)

        booking = connection.execute(
            """
            SELECT id, user_id
            FROM bookings
            WHERE id = %s
            """,
            (booking_id,),
        ).fetchone()

        if booking is None:
            raise HTTPException(
                status_code=404,
                detail="Бронирование не найдено",
            )

        _check_booking_access(user, booking)

        return connection.execute(
            """
            SELECT
                id,
                booking_id,
                amount,
                operation_type,
                status,
                created_at
            FROM payments
            WHERE booking_id = %s
            ORDER BY created_at, id
            """,
            (booking_id,),
        ).fetchall()