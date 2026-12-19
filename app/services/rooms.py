from decimal import Decimal
from datetime import datetime
from psycopg import sql

from app.database import get_connection
from app.schemas.rooms import RoomCreate, RoomUpdate
from app.services.catalog import CatalogService


room_service = CatalogService(
    table="rooms",
    fields=(
        "branch_id",
        "room_type_id",
        "name",
        "capacity",
        "base_hourly_price",
        "status",
    ),
)


def create_room(room: RoomCreate):
    data = room.model_dump()
    data["status"] = "inactive"

    return room_service.create(data)


def get_room_by_id(room_id: int):
    return room_service.get_by_id(room_id)


def update_room(room_id: int, room: RoomUpdate):
    data = room.model_dump(exclude_unset=True)

    return room_service.update(room_id, data)


def delete_room(room_id: int):
    return room_service.delete(room_id)

def get_rooms(
    name: str | None,
    branch_id: int | None,
    room_type_id: int | None,
    capacity_min: int | None,
    price_max: Decimal | None,
    status: str | None,
    sort_by: str,
    order: str,
    limit: int,
    offset: int,
    starts_at: datetime | None = None,
    ends_at: datetime | None = None,
    equipment_ids: list[int] | None = None,
):
    conditions = []
    params = []

    if name is not None:
        conditions.append(sql.SQL("name ILIKE %s"))
        params.append(f"%{name}%")

    if branch_id is not None:
        conditions.append(sql.SQL("branch_id = %s"))
        params.append(branch_id)

    if room_type_id is not None:
        conditions.append(sql.SQL("room_type_id = %s"))
        params.append(room_type_id)

    if capacity_min is not None:
        conditions.append(sql.SQL("capacity >= %s"))
        params.append(capacity_min)

    if price_max is not None:
        conditions.append(sql.SQL("base_hourly_price <= %s"))
        params.append(price_max)

    if status is not None:
        conditions.append(sql.SQL("status = %s"))
        params.append(status)

    if equipment_ids:
        conditions.append(
            sql.SQL(
                """
                NOT EXISTS (
                    SELECT 1
                    FROM unnest(%s::bigint[]) AS required(equipment_id)
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM room_equipment AS re
                        WHERE re.room_id = rooms.id
                          AND re.equipment_id = required.equipment_id
                    )
                )
                """
            )
        )
        params.append(equipment_ids)

    if starts_at is not None and ends_at is not None:
        conditions.append(
            sql.SQL(
                """
                NOT EXISTS (
                    SELECT 1
                    FROM bookings AS b
                    WHERE b.room_id = rooms.id
                      AND b.status <> 'cancelled'
                      AND b.starts_at < %s
                      AND b.ends_at > %s
                )
                """
            )
        )
        params.extend([ends_at, starts_at])

        conditions.append(
            sql.SQL(
                """
                NOT EXISTS (
                    SELECT 1
                    FROM maintenance_blocks AS mb
                    WHERE mb.room_id = rooms.id
                      AND mb.starts_at < %s
                      AND mb.ends_at > %s
                )
                """
            )
        )
        params.extend([ends_at, starts_at])

    where_clause = sql.SQL("")

    if conditions:
        where_clause = sql.SQL("WHERE ") + sql.SQL(" AND ").join(
            conditions
        )

    direction = sql.SQL("ASC") if order == "asc" else sql.SQL("DESC")

    query = sql.SQL(
        """
        SELECT
            id,
            branch_id,
            room_type_id,
            name,
            capacity,
            base_hourly_price,
            status
        FROM rooms
        {}
        ORDER BY {} {}, id ASC
        LIMIT %s OFFSET %s
        """
    ).format(
        where_clause,
        sql.Identifier(sort_by),
        direction,
    )

    params.extend([limit, offset])

    with get_connection() as conn:
        return conn.execute(query, params).fetchall()


def get_room_equipment(room_id: int):
    query = """
        SELECT
            re.room_id,
            re.equipment_id,
            e.name,
            e.unit,
            re.quantity
        FROM room_equipment AS re
        JOIN equipment AS e
            ON re.equipment_id = e.id
        WHERE re.room_id = %s
        ORDER BY e.name, e.id;
    """

    with get_connection() as conn:
        return conn.execute(query, (room_id,)).fetchall()


def set_room_equipment(
    room_id: int,
    equipment_id: int,
    quantity: int,
):
    query = """
        INSERT INTO room_equipment (
            room_id,
            equipment_id,
            quantity
        )
        VALUES (%s, %s, %s)
        ON CONFLICT (room_id, equipment_id)
        DO UPDATE SET quantity = EXCLUDED.quantity;
    """

    select_query = """
        SELECT
            re.room_id,
            re.equipment_id,
            e.name,
            e.unit,
            re.quantity
        FROM room_equipment AS re
        JOIN equipment AS e
            ON re.equipment_id = e.id
        WHERE re.room_id = %s
            AND re.equipment_id = %s;
    """

    with get_connection() as conn:
        conn.execute(
            query,
            (room_id, equipment_id, quantity),
        )

        return conn.execute(
            select_query,
            (room_id, equipment_id),
        ).fetchone()


def delete_room_equipment(room_id: int, equipment_id: int):
    query = """
        DELETE FROM room_equipment
        WHERE room_id = %s
            AND equipment_id = %s
        RETURNING room_id, equipment_id;
    """

    with get_connection() as conn:
        return conn.execute(
            query,
            (room_id, equipment_id),
        ).fetchone()
