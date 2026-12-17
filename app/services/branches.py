from typing import Literal

from psycopg import sql

from app.database import get_connection
from app.schemas.branches import BranchCreate, BranchUpdate


def create_branch(branch: BranchCreate):
    query = """
        INSERT INTO branches (name, address, time_zone)
        VALUES (%s, %s, %s)
        RETURNING id, name, address, time_zone;
    """

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                query,
                (branch.name, branch.address, branch.time_zone),
            )

            return cur.fetchone()


def get_branches(
    name: str | None,
    sort_by: Literal["id", "name", "address"],
    order: Literal["asc", "desc"],
    limit: int,
    offset: int,
):
    direction = sql.SQL("ASC") if order == "asc" else sql.SQL("DESC")

    query = sql.SQL("""
        SELECT id, name, address, time_zone
        FROM branches
        WHERE name ILIKE %s
        ORDER BY {} {}, id ASC
        LIMIT %s OFFSET %s;
    """).format(
        sql.Identifier(sort_by),
        direction,
    )

    search_pattern = f"%{name}%" if name else "%"

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (search_pattern, limit, offset))

            return cur.fetchall()


def get_branch_by_id(branch_id: int):
    query = """
        SELECT id, name, address, time_zone
        FROM branches
        WHERE id = %s;
    """

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (branch_id,))

            return cur.fetchone()


def update_branch(branch_id: int, branch: BranchUpdate):
    data = branch.model_dump(exclude_unset=True)

    fields = sql.SQL(", ").join(
        sql.SQL("{} = %s").format(sql.Identifier(field))
        for field in data
    )

    query = sql.SQL("""
        UPDATE branches
        SET {}
        WHERE id = %s
        RETURNING id, name, address, time_zone;
    """).format(fields)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (*data.values(), branch_id))

            return cur.fetchone()


def delete_branch(branch_id: int):
    query = """
        DELETE FROM branches
        WHERE id = %s
        RETURNING id;
    """

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (branch_id,))

            return cur.fetchone()