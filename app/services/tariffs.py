from app.database import get_connection
from app.schemas.tariffs import TariffRateClose, TariffRateCreate
from app.services.catalog import CatalogService


tariff_service = CatalogService(
    table="tariffs",
    fields=(
        "name",
        "min_duration_minutes",
        "is_active",
    ),
)


def create_rate(tariff_id: int, rate: TariffRateCreate):
    query = """
        INSERT INTO tariff_rates (
            tariff_id,
            valid_from,
            valid_until,
            price_multiplier
        )
        VALUES (%s, %s, %s, %s)
        RETURNING
            id,
            tariff_id,
            valid_from,
            valid_until,
            price_multiplier;
    """

    with get_connection() as conn:
        return conn.execute(
            query,
            (
                tariff_id,
                rate.valid_from,
                rate.valid_until,
                rate.price_multiplier,
            ),
        ).fetchone()


def get_rates(
    tariff_id: int,
    limit: int,
    offset: int,
):
    query = """
        SELECT
            id,
            tariff_id,
            valid_from,
            valid_until,
            price_multiplier
        FROM tariff_rates
        WHERE tariff_id = %s
        ORDER BY valid_from DESC, id DESC
        LIMIT %s OFFSET %s;
    """

    with get_connection() as conn:
        return conn.execute(
            query,
            (tariff_id, limit, offset),
        ).fetchall()


def get_current_rate(tariff_id: int):
    query = """
        SELECT
            tr.id,
            tr.tariff_id,
            tr.valid_from,
            tr.valid_until,
            tr.price_multiplier
        FROM tariff_rates AS tr
        JOIN tariffs AS t
            ON tr.tariff_id = t.id
        WHERE tr.tariff_id = %s
            AND t.is_active = TRUE
            AND tr.valid_from <= CURRENT_TIMESTAMP
            AND (
                tr.valid_until IS NULL
                OR CURRENT_TIMESTAMP < tr.valid_until
            );
    """

    with get_connection() as conn:
        return conn.execute(query, (tariff_id,)).fetchone()


def close_rate(
    tariff_id: int,
    rate_id: int,
    data: TariffRateClose,
):
    query = """
        UPDATE tariff_rates
        SET valid_until = %s
        WHERE id = %s
            AND tariff_id = %s
            AND valid_until IS NULL
            AND valid_from < %s
            AND CURRENT_TIMESTAMP <= %s
        RETURNING
            id,
            tariff_id,
            valid_from,
            valid_until,
            price_multiplier;
    """

    with get_connection() as conn:
        return conn.execute(
            query,
            (
                data.valid_until,
                rate_id,
                tariff_id,
                data.valid_until,
                data.valid_until,
            ),
        ).fetchone()