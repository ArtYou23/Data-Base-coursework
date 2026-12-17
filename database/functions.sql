BEGIN;

-- 1. Расчет стоимости бронирования
CREATE OR REPLACE FUNCTION calculate_booking_cost(
    p_price NUMERIC,
    p_start TIMESTAMPTZ,
    p_end TIMESTAMPTZ,
    p_multiplier NUMERIC,
    p_services_cost NUMERIC DEFAULT 0
)
RETURNS NUMERIC
LANGUAGE SQL
IMMUTABLE
STRICT
AS $$
    SELECT ROUND(
        p_price * EXTRACT(EPOCH FROM (p_end - p_start))
        / 3600 * p_multiplier + p_services_cost, 2
    );
$$;


-- 2. Создание бронирования с дополнительными услугами
CREATE OR REPLACE FUNCTION create_booking(
    p_user_id BIGINT,
    p_room_id BIGINT,
    p_tariff_id BIGINT,
    p_start TIMESTAMPTZ,
    p_end TIMESTAMPTZ,
    p_guest_count INTEGER,
    p_services JSONB DEFAULT '[]'::JSONB
)
RETURNS BIGINT
LANGUAGE plpgsql
AS $$
DECLARE
    v_room rooms%ROWTYPE;
    v_rate_id BIGINT;
    v_multiplier NUMERIC;
    v_min_duration INTEGER;
    v_services_cost NUMERIC := 0;
    v_service_price NUMERIC;
    v_selected JSONB := '[]'::JSONB;
    v_booking_id BIGINT;
    v_amount NUMERIC;
    r RECORD;
BEGIN
    IF p_start IS NULL OR p_end IS NULL
       OR p_end <= p_start THEN
        RAISE EXCEPTION 'Некорректный период бронирования';
    END IF;

    -- Блокируем комнату на время операции
    SELECT * INTO v_room
    FROM rooms
    WHERE id = p_room_id
    FOR UPDATE;

    IF NOT FOUND OR v_room.status <> 'active' THEN
        RAISE EXCEPTION 'Помещение недоступно';
    END IF;

    IF p_guest_count IS NULL OR p_guest_count <= 0
       OR p_guest_count > v_room.capacity THEN
        RAISE EXCEPTION 'Некорректное количество гостей';
    END IF;

    PERFORM 1 FROM users
    WHERE id = p_user_id AND is_active
    FOR SHARE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Пользователь недоступен';
    END IF;

    -- Проверка технической недоступности
    IF EXISTS (
        SELECT 1 FROM maintenance_blocks
        WHERE room_id = p_room_id
          AND starts_at < p_end
          AND ends_at > p_start
    ) THEN
        RAISE EXCEPTION 'Помещение на обслуживании';
    END IF;

    -- Определяем действующую тарифную ставку
    SELECT tr.id, tr.price_multiplier,
           t.min_duration_minutes
    INTO v_rate_id, v_multiplier, v_min_duration
    FROM tariff_rates tr
    JOIN tariffs t ON t.id = tr.tariff_id
    WHERE t.id = p_tariff_id
      AND t.is_active
      AND tr.valid_from <= CURRENT_TIMESTAMP
      AND (tr.valid_until IS NULL
           OR tr.valid_until > CURRENT_TIMESTAMP)
    FOR SHARE OF t, tr;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Действующая тарифная ставка не найдена';
    END IF;

    IF EXTRACT(EPOCH FROM (p_end - p_start)) / 60
       < v_min_duration THEN
        RAISE EXCEPTION 'Недостаточная длительность аренды';
    END IF;

    IF p_services IS NULL
       OR jsonb_typeof(p_services) <> 'array' THEN
        RAISE EXCEPTION 'Некорректный список услуг';
    END IF;

    -- Расчет и фиксация стоимости услуг
    FOR r IN
        SELECT *
        FROM jsonb_to_recordset(p_services)
        AS s(service_id BIGINT, quantity INTEGER)
        ORDER BY service_id
    LOOP
        IF r.quantity IS NULL OR r.quantity <= 0 THEN
            RAISE EXCEPTION 'Некорректное количество услуг';
        END IF;

        SELECT base_price INTO v_service_price
        FROM services
        WHERE id = r.service_id AND is_active
        FOR SHARE;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Услуга недоступна';
        END IF;

        v_services_cost := v_services_cost
            + v_service_price * r.quantity;

        v_selected := v_selected || jsonb_build_array(
            jsonb_build_object(
                'service_id', r.service_id,
                'quantity', r.quantity,
                'price', v_service_price
            )
        );
    END LOOP;

    v_amount := calculate_booking_cost(
        v_room.base_hourly_price,
        p_start, p_end,
        v_multiplier, v_services_cost
    );

    INSERT INTO bookings (
        user_id, room_id, tariff_rate_id,
        starts_at, ends_at, guest_count,
        base_hourly_price_at_booking, total_amount
    )
    VALUES (
        p_user_id, p_room_id, v_rate_id,
        p_start, p_end, p_guest_count,
        v_room.base_hourly_price, v_amount
    )
    RETURNING id INTO v_booking_id;

    INSERT INTO booking_services (
        booking_id, service_id, quantity,
        unit_price_at_booking
    )
    SELECT v_booking_id, service_id, quantity, price
    FROM jsonb_to_recordset(v_selected)
    AS s(service_id BIGINT, quantity INTEGER, price NUMERIC);

    RETURN v_booking_id;
END;
$$;


-- 3. Оплата и подтверждение бронирования
CREATE OR REPLACE FUNCTION confirm_booking_payment(
    p_booking_id BIGINT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_booking bookings%ROWTYPE;
BEGIN
    SELECT * INTO v_booking
    FROM bookings
    WHERE id = p_booking_id
    FOR UPDATE;

    IF NOT FOUND OR v_booking.status <> 'pending' THEN
        RAISE EXCEPTION 'Бронирование не ожидает оплаты';
    END IF;

    INSERT INTO payments (
        booking_id, amount, operation_type, status
    )
    VALUES (
        p_booking_id, v_booking.total_amount,
        'charge', 'succeeded'
    );

    UPDATE bookings
    SET status = 'confirmed'
    WHERE id = p_booking_id;
END;
$$;


-- 4. Отмена бронирования и возврат оплаты
CREATE OR REPLACE FUNCTION cancel_booking(
    p_booking_id BIGINT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_booking bookings%ROWTYPE;
    v_paid NUMERIC;
BEGIN
    SELECT * INTO v_booking
    FROM bookings
    WHERE id = p_booking_id
    FOR UPDATE;

    IF NOT FOUND
       OR v_booking.status NOT IN ('pending', 'confirmed') THEN
        RAISE EXCEPTION 'Невозможно отменить бронирование';
    END IF;

    SELECT amount INTO v_paid
    FROM payments
    WHERE booking_id = p_booking_id
      AND operation_type = 'charge'
      AND status = 'succeeded';

    IF v_paid IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM payments
        WHERE booking_id = p_booking_id
          AND operation_type = 'refund'
          AND status = 'succeeded'
    ) THEN
        INSERT INTO payments (
            booking_id, amount, operation_type, status
        )
        VALUES (
            p_booking_id, v_paid, 'refund', 'succeeded'
        );
    END IF;

    UPDATE bookings
    SET status = 'cancelled'
    WHERE id = p_booking_id;
END;
$$;

COMMIT;