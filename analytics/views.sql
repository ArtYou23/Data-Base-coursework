-- Запускать от владельца базы после database/roles.sql.
BEGIN;

-- Брони без отмен по комнатам. Комнаты без броней имеют значение 0.
CREATE OR REPLACE VIEW public.v_room_booking_counts AS
SELECT
    f.id AS branch_id,
    f.name AS branch,
    r.id AS room_id,
    r.name AS room,
    COUNT(b.id) AS booking_count
FROM public.rooms AS r
JOIN public.branches AS f ON f.id = r.branch_id
LEFT JOIN public.bookings AS b
    ON b.room_id = r.id AND b.status <> 'cancelled'
GROUP BY f.id, f.name, r.id, r.name;

-- Брони по статусам и доля отмен за местный календарный месяц филиала.
CREATE OR REPLACE VIEW public.v_branch_booking_monthly AS
SELECT
    f.id AS branch_id,
    f.name AS branch,
    DATE_TRUNC('month', b.starts_at AT TIME ZONE f.time_zone)::date AS booking_month,
    COUNT(*) AS total_bookings,
    COUNT(*) FILTER (WHERE b.status = 'pending') AS pending_bookings,
    COUNT(*) FILTER (WHERE b.status = 'confirmed') AS confirmed_bookings,
    COUNT(*) FILTER (WHERE b.status = 'completed') AS completed_bookings,
    COUNT(*) FILTER (WHERE b.status = 'cancelled') AS cancelled_bookings,
    ROUND(100.0 * COUNT(*) FILTER (WHERE b.status = 'cancelled') / COUNT(*), 1)
        AS cancellation_pct
FROM public.bookings AS b
JOIN public.rooms AS r ON r.id = b.room_id
JOIN public.branches AS f ON f.id = r.branch_id
GROUP BY f.id, f.name, booking_month;

-- Успешные списания и возвраты за текущий и пять предыдущих местных месяцев.
-- Месяц без платежей даёт нули. Текущий месяц ограничен моментом обновления.
CREATE MATERIALIZED VIEW IF NOT EXISTS public.mv_branch_cash_monthly AS
WITH branch_months AS (
    SELECT
        f.id AS branch_id,
        f.name AS branch,
        f.time_zone,
        DATE_TRUNC('month', CURRENT_TIMESTAMP AT TIME ZONE f.time_zone) AS current_month
    FROM public.branches AS f
), calendar AS (
    SELECT
        f.branch_id,
        f.branch,
        months.month_start::date AS payment_month
    FROM branch_months AS f
    CROSS JOIN LATERAL GENERATE_SERIES(
        f.current_month - INTERVAL '5 months',
        f.current_month,
        INTERVAL '1 month'
    ) AS months(month_start)
), monthly_cash AS (
    SELECT
        f.branch_id,
        DATE_TRUNC('month', p.created_at AT TIME ZONE f.time_zone)::date AS payment_month,
        SUM(p.amount) FILTER (WHERE p.operation_type = 'charge') AS charges,
        SUM(p.amount) FILTER (WHERE p.operation_type = 'refund') AS refunds
    FROM public.payments AS p
    JOIN public.bookings AS b ON b.id = p.booking_id
    JOIN public.rooms AS r ON r.id = b.room_id
    JOIN branch_months AS f ON f.branch_id = r.branch_id
    WHERE p.status = 'succeeded'
      AND p.created_at >= ((f.current_month - INTERVAL '5 months') AT TIME ZONE f.time_zone)
      AND p.created_at <= CURRENT_TIMESTAMP
    GROUP BY f.branch_id, payment_month
), monthly_totals AS (
    SELECT
        c.branch_id,
        c.branch,
        c.payment_month,
        COALESCE(m.charges, 0) AS charges,
        COALESCE(m.refunds, 0) AS refunds,
        COALESCE(m.charges, 0) - COALESCE(m.refunds, 0) AS net_cash
    FROM calendar AS c
    LEFT JOIN monthly_cash AS m
        ON m.branch_id = c.branch_id AND m.payment_month = c.payment_month
)
SELECT
    branch_id,
    branch,
    payment_month,
    charges,
    refunds,
    net_cash,
    SUM(net_cash) OVER (
        PARTITION BY branch_id ORDER BY payment_month ROWS UNBOUNDED PRECEDING
    ) AS net_cash_to_date,
    net_cash - LAG(net_cash) OVER (PARTITION BY branch_id ORDER BY payment_month)
        AS change_vs_previous_month
FROM monthly_totals
WITH NO DATA;

CREATE UNIQUE INDEX IF NOT EXISTS mv_branch_cash_monthly_branch_month_uidx
    ON public.mv_branch_cash_monthly (branch_id, payment_month);

-- Первичное заполнение при установке.
REFRESH MATERIALIZED VIEW public.mv_branch_cash_monthly;

GRANT SELECT ON TABLE
    public.v_room_booking_counts,
    public.v_branch_booking_monthly,
    public.mv_branch_cash_monthly
TO coworking_app;

COMMIT;

-- После загрузки или изменения платежей владелец представления запускает:
-- REFRESH MATERIALIZED VIEW CONCURRENTLY public.mv_branch_cash_monthly;
