BEGIN;

-- 5. Изменение интервала неоплаченного бронирования
CREATE OR REPLACE FUNCTION public.reschedule_booking(
    p_booking_id BIGINT,
    p_start TIMESTAMPTZ DEFAULT NULL,
    p_end TIMESTAMPTZ DEFAULT NULL
)
RETURNS BIGINT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_room_id BIGINT;
    v_booking public.bookings%ROWTYPE;
    v_start TIMESTAMPTZ;
    v_end TIMESTAMPTZ;
    v_multiplier NUMERIC;
    v_min_duration INTEGER;
    v_services_cost NUMERIC;
    v_amount NUMERIC;
BEGIN
    IF p_start IS NULL AND p_end IS NULL THEN
        RAISE EXCEPTION USING ERRCODE = '22023',
            MESSAGE = 'Не указано новое время бронирования';
    END IF;

    -- Сначала блокируем помещение, затем бронь — как при создании брони.
    SELECT room_id INTO v_room_id
    FROM public.bookings
    WHERE id = p_booking_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE = 'P0002',
            MESSAGE = 'Бронирование не найдено';
    END IF;

    PERFORM 1 FROM public.rooms
    WHERE id = v_room_id
    FOR UPDATE;

    SELECT * INTO v_booking
    FROM public.bookings
    WHERE id = p_booking_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE = 'P0002',
            MESSAGE = 'Бронирование не найдено';
    END IF;

    IF v_booking.room_id IS DISTINCT FROM v_room_id THEN
        RAISE EXCEPTION USING ERRCODE = '40001',
            MESSAGE = 'Помещение изменилось, повторите операцию';
    END IF;

    IF v_booking.status <> 'pending' OR EXISTS (
        SELECT 1 FROM public.payments
        WHERE booking_id = p_booking_id
          AND status IN ('pending', 'succeeded')
    ) THEN
        RAISE EXCEPTION
            'Изменять можно только бронирования без начатой оплаты';
    END IF;

    -- NULL для одного аргумента означает, что его значение не меняется.
    v_start := COALESCE(p_start, v_booking.starts_at);
    v_end := COALESCE(p_end, v_booking.ends_at);

    IF NOT isfinite(v_start) OR NOT isfinite(v_end)
       OR v_end <= v_start THEN
        RAISE EXCEPTION USING ERRCODE = '22023',
            MESSAGE = 'Некорректный период бронирования';
    END IF;

    -- Используем ставку, зафиксированную при создании, а не новую ставку.
    SELECT tr.price_multiplier, t.min_duration_minutes
    INTO v_multiplier, v_min_duration
    FROM public.tariff_rates tr
    JOIN public.tariffs t ON t.id = tr.tariff_id
    WHERE tr.id = v_booking.tariff_rate_id
    FOR SHARE OF t, tr;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Тарифная ставка не найдена';
    END IF;

    IF EXTRACT(EPOCH FROM (v_end - v_start)) / 60 < v_min_duration THEN
        RAISE EXCEPTION USING ERRCODE = '22023',
            MESSAGE = 'Недостаточная длительность аренды';
    END IF;

    SELECT COALESCE(SUM(quantity * unit_price_at_booking), 0)
    INTO v_services_cost
    FROM public.booking_services
    WHERE booking_id = p_booking_id;

    v_amount := public.calculate_booking_cost(
        v_booking.base_hourly_price_at_booking,
        v_start, v_end, v_multiplier, v_services_cost
    );

    -- Триггер bookings_check_room проверит состояние, вместимость и
    -- технические блокировки. EXCLUDE bookings_no_overlap проверит
    -- пересечение с другими бронями, а bookings_audit запишет изменение.
    UPDATE public.bookings
    SET starts_at = v_start,
        ends_at = v_end,
        total_amount = v_amount
    WHERE id = p_booking_id;

    RETURN p_booking_id;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.reschedule_booking(
    BIGINT, TIMESTAMPTZ, TIMESTAMPTZ
) FROM PUBLIC;

-- Доступ приложения к изменению интервала бронирования
REVOKE EXECUTE ON FUNCTION public.reschedule_booking(
    BIGINT, TIMESTAMPTZ, TIMESTAMPTZ
) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.reschedule_booking(
    BIGINT, TIMESTAMPTZ, TIMESTAMPTZ
) TO coworking_app;

COMMIT;
