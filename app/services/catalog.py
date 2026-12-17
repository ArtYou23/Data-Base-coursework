from psycopg import sql

from app.database import get_connection


class CatalogService:
    def __init__(self, table: str, fields: tuple[str, ...]):
        self.table = sql.Identifier(table)
        self.fields = fields

        self.columns = sql.SQL(", ").join(
            sql.Identifier(field)
            for field in ("id", *fields)
        )

    def create(self, data: dict):
        columns = sql.SQL(", ").join(
            sql.Identifier(field) for field in self.fields
        )

        placeholders = sql.SQL(", ").join(
            sql.Placeholder() for _ in self.fields
        )

        query = sql.SQL("""
            INSERT INTO {} ({})
            VALUES ({})
            RETURNING {};
        """).format(
            self.table,
            columns,
            placeholders,
            self.columns,
        )

        values = tuple(data[field] for field in self.fields)

        with get_connection() as conn:
            return conn.execute(query, values).fetchone()

    def get_all(
        self,
        name: str | None,
        sort_by: str,
        order: str,
        limit: int,
        offset: int,
    ):
        direction = sql.SQL("ASC") if order == "asc" else sql.SQL("DESC")

        query = sql.SQL("""
            SELECT {}
            FROM {}
            WHERE name ILIKE %s
            ORDER BY {} {}, id ASC
            LIMIT %s OFFSET %s;
        """).format(
            self.columns,
            self.table,
            sql.Identifier(sort_by),
            direction,
        )

        pattern = f"%{name}%" if name else "%"

        with get_connection() as conn:
            return conn.execute(
                query,
                (pattern, limit, offset),
            ).fetchall()

    def get_by_id(self, item_id: int):
        query = sql.SQL("""
            SELECT {}
            FROM {}
            WHERE id = %s;
        """).format(
            self.columns,
            self.table,
        )

        with get_connection() as conn:
            return conn.execute(query, (item_id,)).fetchone()

    def update(self, item_id: int, data: dict):
        if not data or not set(data).issubset(self.fields):
            raise ValueError("Некорректный набор полей")

        assignments = sql.SQL(", ").join(
            sql.SQL("{} = %s").format(sql.Identifier(field))
            for field in data
        )

        query = sql.SQL("""
            UPDATE {}
            SET {}
            WHERE id = %s
            RETURNING {};
        """).format(
            self.table,
            assignments,
            self.columns,
        )

        with get_connection() as conn:
            return conn.execute(
                query,
                (*data.values(), item_id),
            ).fetchone()

    def delete(self, item_id: int):
        query = sql.SQL("""
            DELETE FROM {}
            WHERE id = %s
            RETURNING id;
        """).format(self.table)

        with get_connection() as conn:
            return conn.execute(query, (item_id,)).fetchone()