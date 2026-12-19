from app.database import get_connection
from app.schemas.reports import MonthlyFilters, PeriodFilters


def get_occupancy(filters: PeriodFilters):
    # Clip paid booking intervals to the requested half-open time window.
    query = """
        WITH bounds AS (
            SELECT
                COALESCE(
                    %(date_from)s::timestamptz,
                    %(date_to)s::timestamptz - INTERVAL '168 hours',
                    CURRENT_TIMESTAMP
                ) AS date_from,
                COALESCE(
                    %(date_to)s::timestamptz,
                    %(date_from)s::timestamptz + INTERVAL '168 hours',
                    CURRENT_TIMESTAMP + INTERVAL '168 hours'
                ) AS date_to
        ), room_totals AS (
            SELECT
                f.id AS branch_id,
                f.name AS branch,
                r.id AS room_id,
                r.name AS room,
                p.date_from,
                p.date_to,
                COUNT(b.id) AS booking_count,
                EXTRACT(EPOCH FROM (p.date_to - p.date_from)) AS period_seconds,
                COALESCE(
                    SUM(EXTRACT(EPOCH FROM (
                        LEAST(b.ends_at, p.date_to) - GREATEST(b.starts_at, p.date_from)
                    ))) FILTER (WHERE b.id IS NOT NULL),
                    0
                ) AS booked_seconds
            FROM public.rooms AS r
            JOIN public.branches AS f ON f.id = r.branch_id
            CROSS JOIN bounds AS p
            LEFT JOIN public.bookings AS b
                ON b.room_id = r.id
                AND b.status IN ('confirmed', 'completed')
                AND b.starts_at < p.date_to
                AND b.ends_at > p.date_from
            WHERE r.status = 'active'
              AND (%(branch_id)s::bigint IS NULL OR f.id = %(branch_id)s)
            GROUP BY f.id, f.name, r.id, r.name, p.date_from, p.date_to
        )
        SELECT
            branch_id, branch, room_id, room, booking_count,
            date_from, date_to,
            ROUND(period_seconds / 3600, 2) AS period_hours,
            ROUND(booked_seconds / 3600, 2) AS booked_hours,
            ROUND(100 * booked_seconds / period_seconds, 2) AS occupancy_pct
        FROM room_totals
        ORDER BY booked_hours DESC, branch_id, room_id
    """
    with get_connection() as connection:
        return connection.execute(query, filters.model_dump()).fetchall()


def get_room_bookings(filters: PeriodFilters):
    if filters.date_from is None and filters.date_to is None:
        query = """
            SELECT branch_id, branch, room_id, room, booking_count
            FROM public.v_room_booking_counts
            WHERE (%(branch_id)s::bigint IS NULL OR branch_id = %(branch_id)s)
            ORDER BY booking_count DESC, branch_id, room_id
        """
    else:
        # Keep the zero-count rooms and restrict individual bookings before grouping.
        query = """
            SELECT
                f.id AS branch_id,
                f.name AS branch,
                r.id AS room_id,
                r.name AS room,
                COUNT(b.id) AS booking_count
            FROM public.rooms AS r
            JOIN public.branches AS f ON f.id = r.branch_id
            LEFT JOIN public.bookings AS b
                ON b.room_id = r.id
                AND b.status <> 'cancelled'
                AND (%(date_from)s::timestamptz IS NULL OR b.starts_at >= %(date_from)s)
                AND (%(date_to)s::timestamptz IS NULL OR b.starts_at < %(date_to)s)
            WHERE (%(branch_id)s::bigint IS NULL OR f.id = %(branch_id)s)
            GROUP BY f.id, f.name, r.id, r.name
            ORDER BY booking_count DESC, branch_id, room_id
        """
    with get_connection() as connection:
        return connection.execute(query, filters.model_dump()).fetchall()


def get_monthly_bookings(filters: MonthlyFilters):
    query = """
        SELECT
            branch_id, branch, booking_month, total_bookings, pending_bookings,
            confirmed_bookings, completed_bookings, cancelled_bookings, cancellation_pct
        FROM public.v_branch_booking_monthly
        WHERE (%(branch_id)s::bigint IS NULL OR branch_id = %(branch_id)s)
          AND (%(date_from)s::date IS NULL OR booking_month >= %(date_from)s)
          AND (%(date_to)s::date IS NULL OR booking_month < %(date_to)s)
        ORDER BY booking_month DESC, branch_id
    """
    with get_connection() as connection:
        return connection.execute(query, filters.model_dump()).fetchall()


def get_cash_flow(filters: MonthlyFilters):
    query = """
        SELECT
            branch_id, branch, payment_month, charges, refunds, net_cash,
            net_cash_to_date, change_vs_previous_month
        FROM public.mv_branch_cash_monthly
        WHERE (%(branch_id)s::bigint IS NULL OR branch_id = %(branch_id)s)
          AND (%(date_from)s::date IS NULL OR payment_month >= %(date_from)s)
          AND (%(date_to)s::date IS NULL OR payment_month < %(date_to)s)
        ORDER BY branch_id, payment_month
    """
    with get_connection() as connection:
        return connection.execute(query, filters.model_dump()).fetchall()
