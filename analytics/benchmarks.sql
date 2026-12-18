-- Замеры трёх запросов из analytics/queries.sql.
-- Запускайте через psql -v ON_ERROR_STOP=1 -f analytics/benchmarks.sql.
-- Для сравнения сделайте несколько прогонов на одной нагрузочной БД:
-- сначала без трёх индексов из indexes.sql, затем после его применения.
-- Статистика таблиц должна быть актуальна, а данные одинаковы в обеих сериях.
BEGIN READ ONLY;
SET LOCAL jit = off;

-- 5. Клиенты с числом завершённых броней выше среднего среди клиентов
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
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
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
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

-- 8. Пиковые часы начала встреч за 30 полных местных дней.
EXPLAIN (ANALYZE, BUFFERS, TIMING OFF)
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

COMMIT;
