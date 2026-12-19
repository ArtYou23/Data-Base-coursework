from datetime import datetime

from psycopg import sql

from app.database import get_connection
from app.schemas.maintenance import (
    MaintenanceCreate,
    MaintenanceUpdate,
)


def create_maintenance_block(data: MaintenanceCreate):
    query = """
        INSERT INTO maintenance_blocks (
            room_id,
            starts_at,
            ends_at,
            reason
        )
        VALUES (%s, %s, %s, %s)
        RETURNING
            id,
            room_id,
            starts_at,
            ends_at,
            reason;
    """

    with get_connection() as conn:
        return conn.execute(
            query,
            (
                data.room_id,
                data.starts_at,
                data.ends_at,
                data.reason,
            ),
        ).fetchone()


def get_maintenance_blocks(
    room_id: int | None,
    starts_at: datetime | None,
    ends_at: datetime | None,
    sort_by: str,
    order: str,
    limit: int,
    offset: int,
):
    conditions = []
    params = []

    if room_id is not None:
        conditions.append(sql.SQL("room_id = %s"))
        params.append(room_id)

    if starts_at is not None:
        conditions.append(sql.SQL("ends_at > %s"))
        params.append(starts_at)

    if ends_at is not None:
        conditions.append(sql.SQL("starts_at < %s"))
        params.append(ends_at)

    where_clause = sql.SQL("")

    if conditions:
        where_clause = sql.SQL("WHERE ") + sql.SQL(" AND ").join(
            conditions
        )

    direction = sql.SQL("ASC") if order == "asc" else sql.SQL("DESC")

    query = sql.SQL("""
        SELECT
            id,
            room_id,
            starts_at,
            ends_at,
            reason
        FROM maintenance_blocks
        {}
        ORDER BY {} {}, id ASC
        LIMIT %s OFFSET %s;
    """).format(
        where_clause,
        sql.Identifier(sort_by),
        direction,
    )

    params.extend([limit, offset])

    with get_connection() as conn:
        return conn.execute(query, params).fetchall()


def get_maintenance_block_by_id(block_id: int):
    query = """
        SELECT
            id,
            room_id,
            starts_at,
            ends_at,
            reason
        FROM maintenance_blocks
        WHERE id = %s;
    """

    with get_connection() as conn:
        return conn.execute(
            query,
            (block_id,),
        ).fetchone()


def update_maintenance_block(
    block_id: int,
    block: MaintenanceUpdate,
):
    data = block.model_dump(exclude_unset=True)

    assignments = sql.SQL(", ").join(
        sql.SQL("{} = %s").format(sql.Identifier(field))
        for field in data
    )

    query = sql.SQL("""
        UPDATE maintenance_blocks
        SET {}
        WHERE id = %s
        RETURNING
            id,
            room_id,
            starts_at,
            ends_at,
            reason;
    """).format(assignments)

    with get_connection() as conn:
        return conn.execute(
            query,
            (*data.values(), block_id),
        ).fetchone()