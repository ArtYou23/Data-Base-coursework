from datetime import datetime

from fastapi import HTTPException
from psycopg import sql
from psycopg.types.json import Jsonb

from app.database import get_connection
from app.schemas.bookings import BookingCreate, BookingUpdate

def create_booking(data: BookingCreate, user_id: int):
    services = [
        service.model_dump()
        for service in data.services
    ]

    with get_connection() as connection:
        booking = connection.execute(
            """
            SELECT create_booking(
                %s, %s, %s, %s, %s, %s, %s
            ) AS booking_id
            """,
            (
                user_id,
                data.room_id,
                data.tariff_id,
                data.starts_at,
                data.ends_at,
                data.guest_count,
                Jsonb(services),
            ),
        ).fetchone()

        return connection.execute(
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
            """,
            (booking["booking_id"],),
        ).fetchone()

def get_bookings(
    user_id: int | None = None,
    room_id: int | None = None,
    status: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    sort_by: str = "id",
    order: str = "asc",
    limit: int = 20,
    offset: int = 0,
):
    allowed_sort_fields = {
        "id",
        "starts_at",
        "ends_at",
        "total_amount",
        "created_at",
        "status",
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

    if date_from is not None and date_to is not None:
        if date_from >= date_to:
            raise HTTPException(
                status_code=422,
                detail="Некорректный период фильтрации",
            )

    conditions = []
    params = []

    if user_id is not None:
        conditions.append(sql.SQL("user_id = %s"))
        params.append(user_id)

    if room_id is not None:
        conditions.append(sql.SQL("room_id = %s"))
        params.append(room_id)

    if status is not None:
        conditions.append(sql.SQL("status = %s"))
        params.append(status)

    if date_from is not None:
        conditions.append(sql.SQL("ends_at > %s"))
        params.append(date_from)

    if date_to is not None:
        conditions.append(sql.SQL("starts_at < %s"))
        params.append(date_to)

    query = sql.SQL(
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
        """
    )

    if conditions:
        query += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(
            conditions
        )

    query += sql.SQL(
        " ORDER BY {} {}, id ASC LIMIT %s OFFSET %s"
    ).format(
        sql.Identifier(sort_by),
        sql.SQL(order.upper()),
    )

    params.extend([limit, offset])

    with get_connection() as connection:
        return connection.execute(query, params).fetchall()

def get_booking_by_id(booking_id: int):
    with get_connection() as connection:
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
            """,
            (booking_id,),
        ).fetchone()

    if booking is None:
        raise HTTPException(
            status_code=404,
            detail="Бронирование не найдено",
        )

    return booking

def get_booking_services(booking_id: int):
    with get_connection() as connection:
        booking = connection.execute(
            """
            SELECT id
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

        return connection.execute(
            """
            SELECT
                booking_id,
                service_id,
                quantity,
                unit_price_at_booking
            FROM booking_services
            WHERE booking_id = %s
            ORDER BY service_id
            """,
            (booking_id,),
        ).fetchall()

def reschedule_booking(
    booking_id: int,
    data: BookingUpdate,
    user: dict,
):
    with get_connection() as connection:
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

        if (
            user["role"] != "admin"
            and booking["user_id"] != user["id"]
        ):
            raise HTTPException(
                status_code=403,
                detail="Нет доступа к изменению бронирования",
            )

        connection.execute(
            """
            SELECT public.reschedule_booking(
                %s::bigint,
                %s::timestamptz,
                %s::timestamptz
            )
            """,
            (
                booking_id,
                data.starts_at,
                data.ends_at,
            ),
        )

        return connection.execute(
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
            """,
            (booking_id,),
        ).fetchone()