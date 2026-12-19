-- Интеграционные тесты reschedule_booking.
-- Запускать целиком от postgres (или владельца БД с доступом к роли).
-- Все тестовые записи откатываются.
BEGIN;
SET LOCAL ROLE coworking_app;

DO $$
DECLARE
    v_tag TEXT := replace(gen_random_uuid()::text, '-', '');
    v_base TIMESTAMPTZ := CURRENT_TIMESTAMP + INTERVAL '7 days';
    v_user BIGINT;
    v_branch BIGINT;
    v_type BIGINT;
    v_room BIGINT;
    v_tariff BIGINT;
    v_service BIGINT;
    v_booking BIGINT;
    v_other BIGINT;
    v_amount NUMERIC;
    v_end TIMESTAMPTZ;
BEGIN
    INSERT INTO users (full_name, email, password_hash)
    VALUES ('Тест переноса', v_tag || '@example.invalid', 'test-only')
    RETURNING id INTO v_user;

    INSERT INTO branches (name, address)
    VALUES ('TEST ' || v_tag, 'TEST address')
    RETURNING id INTO v_branch;

    INSERT INTO room_types (name)
    VALUES ('TEST ' || v_tag) RETURNING id INTO v_type;

    INSERT INTO rooms (branch_id, room_type_id, name, capacity, base_hourly_price)
    VALUES (v_branch, v_type, 'TEST room', 10, 1000)
    RETURNING id INTO v_room;

    INSERT INTO tariffs (name, min_duration_minutes)
    VALUES ('TEST ' || v_tag, 30) RETURNING id INTO v_tariff;

    INSERT INTO tariff_rates (tariff_id, valid_from, price_multiplier)
    VALUES (v_tariff, CURRENT_TIMESTAMP - INTERVAL '1 day', 1.25);

    INSERT INTO services (name, base_price)
    VALUES ('TEST ' || v_tag, 200) RETURNING id INTO v_service;

    v_booking := create_booking(
        v_user, v_room, v_tariff,
        v_base, v_base + INTERVAL '1 hour', 2,
        jsonb_build_array(jsonb_build_object('service_id', v_service, 'quantity', 2))
    );

    v_other := create_booking(
        v_user, v_room, v_tariff,
        v_base + INTERVAL '4 hours', v_base + INTERVAL '5 hours', 2
    );

    INSERT INTO maintenance_blocks (room_id, starts_at, ends_at, reason)
    VALUES (v_room, v_base + INTERVAL '6 hours',
            v_base + INTERVAL '7 hours', 'TEST maintenance');

    -- 1. Роль может вызывать функцию, но не обновлять интервал напрямую.
    IF NOT has_function_privilege(current_user,
        'public.reschedule_booking(bigint,timestamptz,timestamptz)', 'EXECUTE')
        OR has_column_privilege(current_user, 'public.bookings', 'starts_at', 'UPDATE')
        OR has_column_privilege(current_user, 'public.bookings', 'total_amount', 'UPDATE')
    THEN
        RAISE EXCEPTION 'FAIL: права доступа';
    END IF;
    RAISE NOTICE 'PASS 1: права доступа';

    -- Меняем текущие цены: бронирование должно хранить старые цены.
    UPDATE rooms SET base_hourly_price = 2000 WHERE id = v_room;
    UPDATE services SET base_price = 300 WHERE id = v_service;
    UPDATE tariff_rates SET valid_until = CURRENT_TIMESTAMP
    WHERE tariff_id = v_tariff;
    INSERT INTO tariff_rates (tariff_id, valid_from, price_multiplier)
    VALUES (v_tariff, CURRENT_TIMESTAMP, 2);

    -- 2. Перенос на 2 часа: 1000 * 2 * 1.25 + 200 * 2 = 2900.
    IF reschedule_booking(v_booking, v_base + INTERVAL '1 hour',
                          v_base + INTERVAL '3 hours') <> v_booking THEN
        RAISE EXCEPTION 'FAIL: неверный ID';
    END IF;
    SELECT total_amount INTO v_amount FROM bookings WHERE id = v_booking;
    IF v_amount IS DISTINCT FROM 2900::NUMERIC THEN
        RAISE EXCEPTION 'FAIL: сумма %, ожидалось 2900', v_amount;
    END IF;
    RAISE NOTICE 'PASS 2: перенос и исторические цены';

    -- 3. Частичный PATCH и соседние интервалы (без пересечения).
    PERFORM reschedule_booking(v_booking, NULL, v_base + INTERVAL '4 hours');
    SELECT total_amount INTO v_amount FROM bookings WHERE id = v_booking;
    IF v_amount IS DISTINCT FROM 4150::NUMERIC THEN
        RAISE EXCEPTION 'FAIL: сумма %, ожидалось 4150', v_amount;
    END IF;
    RAISE NOTICE 'PASS 3: частичный PATCH, соседние интервалы';

    -- 4. Пересечение с другим бронированием.
    BEGIN
        PERFORM reschedule_booking(v_booking, NULL, v_base + INTERVAL '4 hours 30 minutes');
        RAISE EXCEPTION USING ERRCODE = 'XX000', MESSAGE = 'FAIL: пересечение разрешено';
    EXCEPTION WHEN exclusion_violation THEN
        RAISE NOTICE 'PASS 4: пересечение запрещено (23P01)';
    END;

    -- 5. Пересечение с обслуживанием.
    BEGIN
        PERFORM reschedule_booking(v_booking, v_base + INTERVAL '6 hours',
                                   v_base + INTERVAL '7 hours');
        RAISE EXCEPTION USING ERRCODE = 'XX000', MESSAGE = 'FAIL: обслуживание проигнорировано';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Помещение на обслуживании' THEN RAISE; END IF;
        RAISE NOTICE 'PASS 5: обслуживание запрещает перенос';
    END;

    -- 6. Тарифная минимальная длительность.
    BEGIN
        PERFORM reschedule_booking(v_booking, v_base, v_base + INTERVAL '15 minutes');
        RAISE EXCEPTION USING ERRCODE = 'XX000', MESSAGE = 'FAIL: минимальная длительность';
    EXCEPTION WHEN invalid_parameter_value THEN
        RAISE NOTICE 'PASS 6: минимальная длительность';
    END;

    -- 7. Некорректный интервал.
    BEGIN
        PERFORM reschedule_booking(v_booking, v_base, v_base);
        RAISE EXCEPTION USING ERRCODE = 'XX000', MESSAGE = 'FAIL: некорректный интервал';
    EXCEPTION WHEN invalid_parameter_value THEN
        RAISE NOTICE 'PASS 7: некорректный интервал';
    END;

    -- 8. Неудачные операции не меняют интервал и сумму.
    SELECT ends_at, total_amount INTO v_end, v_amount
    FROM bookings WHERE id = v_booking;
    IF v_end IS DISTINCT FROM v_base + INTERVAL '4 hours'
       OR v_amount IS DISTINCT FROM 4150::NUMERIC THEN
        RAISE EXCEPTION 'FAIL: нарушена атомарность';
    END IF;
    RAISE NOTICE 'PASS 8: атомарность';

    -- 9. Оплаченное бронирование перенести нельзя.
    PERFORM confirm_booking_payment(v_booking);
    BEGIN
        PERFORM reschedule_booking(v_booking, NULL, v_base + INTERVAL '3 hours');
        RAISE EXCEPTION USING ERRCODE = 'XX000', MESSAGE = 'FAIL: перенос после оплаты';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Изменять можно только бронирования без начатой оплаты'
            THEN RAISE; END IF;
        RAISE NOTICE 'PASS 9: запрет переноса после оплаты';
    END;

    -- 10. Несуществующий ID.
    BEGIN
        PERFORM reschedule_booking(-1, v_base, v_base + INTERVAL '1 hour');
        RAISE EXCEPTION USING ERRCODE = 'XX000', MESSAGE = 'FAIL: отсутствующая бронь';
    EXCEPTION WHEN no_data_found THEN
        RAISE NOTICE 'PASS 10: отсутствующая бронь (P0002)';
    END;

    PERFORM set_config('coworking.reschedule_test_id', v_booking::TEXT, TRUE);
END;
$$;

RESET ROLE;

-- 11. Проверяем аудит от владельца, поскольку coworking_app не имеет SELECT.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM audit_log
        WHERE table_name = 'bookings'
          AND record_id = current_setting('coworking.reschedule_test_id')::BIGINT
          AND operation = 'UPDATE'
          AND (old_data->>'total_amount')::NUMERIC = 1650
          AND (new_data->>'total_amount')::NUMERIC = 2900
    ) THEN
        RAISE EXCEPTION 'FAIL: изменение не попало в аудит';
    END IF;
    RAISE NOTICE 'PASS 11: аудит изменения';
    RAISE NOTICE 'ALL 11 RESCHEDULE TESTS PASSED';
END;
$$;

ROLLBACK;
