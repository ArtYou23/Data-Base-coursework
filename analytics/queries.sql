-- 1. Количество броней без отмен по филиалам и переговорным.
SELECT
    f.name AS branch,
    r.name AS room,
    COUNT(b.id) AS booking_count
FROM public.rooms AS r
JOIN public.branches AS f ON f.id = r.branch_id
LEFT JOIN public.bookings AS b
    ON b.room_id = r.id AND b.status <> 'cancelled'
GROUP BY f.id, f.name, r.id, r.name
ORDER BY booking_count DESC, f.name, r.name, r.id;

-- 2. Брони по статусам и доля отмен в каждом филиале за календарный месяц.
-- Месяц определяется по времени начала брони в часовом поясе филиала.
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
GROUP BY f.id, f.name, booking_month
ORDER BY booking_month DESC, f.name, f.id;

-- 3. Популярность услуг и их стоимость по завершённым бронированиям.
SELECT
    s.name AS service,
    COUNT(DISTINCT bs.booking_id) AS completed_bookings,
    SUM(bs.quantity) AS units,
    SUM(bs.quantity * bs.unit_price_at_booking) AS booked_service_amount
FROM public.booking_services AS bs
JOIN public.services AS s ON s.id = bs.service_id
JOIN public.bookings AS b ON b.id = bs.booking_id
WHERE b.status = 'completed'
GROUP BY s.id, s.name
ORDER BY units DESC, s.name;

-- 4. Средний чек и длительность завершённых бронирований по тарифам.
-- Используется итоговая стоимость, зафиксированная в каждой брони.
SELECT
    t.name AS tariff,
    COUNT(*) AS completed_bookings,
    ROUND(AVG(EXTRACT(EPOCH FROM (b.ends_at - b.starts_at)) / 60), 1)
        AS avg_duration_minutes,
    ROUND(AVG(b.total_amount), 2) AS avg_booking_amount,
    SUM(b.total_amount) AS total_booking_amount
FROM public.bookings AS b
JOIN public.tariff_rates AS tr ON tr.id = b.tariff_rate_id
JOIN public.tariffs AS t ON t.id = tr.tariff_id
WHERE b.status = 'completed'
GROUP BY t.id, t.name
ORDER BY completed_bookings DESC, t.name;

-- 5. Клиенты с числом завершённых броней выше среднего среди клиентов
-- с хотя бы одной завершённой бронью.
SELECT
    u.id AS user_id,
    u.full_name,
    COUNT(*) AS completed_bookings,
    SUM(b.total_amount) AS total_booking_amount
FROM public.bookings AS b
JOIN public.users AS u ON u.id = b.user_id
WHERE b.status = 'completed'
GROUP BY u.id, u.full_name
HAVING COUNT(*) > (
    SELECT AVG(per_user.booking_count)
    FROM (
        SELECT COUNT(*) AS booking_count
        FROM public.bookings
        WHERE status = 'completed'
        GROUP BY user_id
    ) AS per_user
)
ORDER BY completed_bookings DESC, u.id;

-- 6. Подтверждённые брони и занятые ими часы в активных комнатах
-- на ближайшие 168 часов. Интервалы ограничены границами этого окна.
SELECT
    f.id AS branch_id,
    f.name AS branch,
    r.id AS room_id,
    r.name AS room,
    COUNT(b.id) AS confirmed_bookings,
    COALESCE(
        ROUND(
            SUM(EXTRACT(EPOCH FROM (
                LEAST(b.ends_at, CURRENT_TIMESTAMP + INTERVAL '168 hours')
                - GREATEST(b.starts_at, CURRENT_TIMESTAMP)
            ))) FILTER (WHERE b.id IS NOT NULL) / 3600,
            2
        ),
        0
    ) AS booked_hours
FROM public.rooms AS r
JOIN public.branches AS f ON f.id = r.branch_id
LEFT JOIN public.bookings AS b
    ON b.room_id = r.id
    AND b.status = 'confirmed'
    AND b.starts_at < CURRENT_TIMESTAMP + INTERVAL '168 hours'
    AND b.ends_at > CURRENT_TIMESTAMP
WHERE r.status = 'active'
GROUP BY f.id, f.name, r.id, r.name
ORDER BY booked_hours DESC, f.name, r.name, r.id;

-- 7. Отчёт о движении денег по филиалам за текущий и пять предыдущих месяцев.
-- Успешные списания и возвраты относятся к месяцу проведения платежа.
-- Текущий месяц показан по настоящий момент, месяцы без платежей дают нули.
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
ORDER BY branch, branch_id, payment_month;

-- 8. Пиковые часы начала встреч за 30 полных местных дней.
-- Отдельно для будней и выходных, только завершённые брони.
-- Доля считается по всем часам группы. При равенстве часы делят место.
WITH local_bookings AS (
    SELECT
        f.id AS branch_id,
        f.name AS branch,
        b.starts_at AT TIME ZONE f.time_zone AS local_start
    FROM public.bookings AS b
    JOIN public.rooms AS r ON r.id = b.room_id
    JOIN public.branches AS f ON f.id = r.branch_id
    CROSS JOIN LATERAL (
        SELECT DATE_TRUNC('day', CURRENT_TIMESTAMP AT TIME ZONE f.time_zone) AS today
    ) AS bounds
    WHERE b.status = 'completed'
      AND b.starts_at >= ((bounds.today - INTERVAL '30 days') AT TIME ZONE f.time_zone)
      AND b.starts_at < (bounds.today AT TIME ZONE f.time_zone)
), hourly_counts AS (
    SELECT
        branch_id,
        branch,
        CASE WHEN EXTRACT(ISODOW FROM local_start) >= 6 THEN 'weekend' ELSE 'weekday' END
            AS day_type,
        EXTRACT(HOUR FROM local_start)::integer AS start_hour,
        COUNT(*) AS completed_bookings
    FROM local_bookings
    GROUP BY branch_id, branch, day_type, start_hour
), ranked_hours AS (
    SELECT
        branch_id,
        branch,
        day_type,
        start_hour,
        completed_bookings,
        DENSE_RANK() OVER (
            PARTITION BY branch_id, day_type ORDER BY completed_bookings DESC
        ) AS demand_rank,
        SUM(completed_bookings) OVER (PARTITION BY branch_id, day_type) AS day_type_bookings
    FROM hourly_counts
)
SELECT
    branch_id,
    branch,
    day_type,
    start_hour,
    completed_bookings,
    demand_rank,
    ROUND(100.0 * completed_bookings / day_type_bookings, 1) AS share_of_day_type_pct
FROM ranked_hours
WHERE demand_rank <= 3
ORDER BY branch, branch_id, day_type, demand_rank, start_hour;
