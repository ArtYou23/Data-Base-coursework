-- Автоматизированные проверки БД coworking_db.
-- Запускать целиком от владельца БД после schema, constraints,
-- functions, triggers и roles. Тестовые записи откатываются.

BEGIN;
SET LOCAL client_min_messages = notice;
SET LOCAL ROLE coworking_app;

DO $$
DECLARE
    v_tag TEXT := 'test_' || pg_current_xact_id()::text;
    v_start TIMESTAMPTZ := date_trunc('hour', CURRENT_TIMESTAMP)
                           + INTERVAL '1 day';
    v_end TIMESTAMPTZ := v_start + INTERVAL '3 hours';
    v_user BIGINT;
    v_branch BIGINT;
    v_type BIGINT;
    v_room BIGINT;
    v_equipment BIGINT;
    v_tariff BIGINT;
    v_rate BIGINT;
    v_service BIGINT;
    v_booking BIGINT;
    v_services JSONB;
    v_duplicate_services JSONB;
    v_status TEXT;
    v_total NUMERIC;
    v_count BIGINT;
BEGIN
    -- Подготовка независимых тестовых данных
    INSERT INTO users (full_name, email, password_hash)
    VALUES ('Тестовый клиент', v_tag || '@example.invalid', 'test-only')
    RETURNING id INTO v_user;

    INSERT INTO branches (name, address)
    VALUES (v_tag, 'Тестовый адрес')
    RETURNING id INTO v_branch;

    INSERT INTO room_types (name)
    VALUES (v_tag)
    RETURNING id INTO v_type;

    INSERT INTO rooms (branch_id, room_type_id, name, capacity, base_hourly_price)
    VALUES (v_branch, v_type, v_tag, 4, 1000)
    RETURNING id INTO v_room;

    INSERT INTO equipment (name)
    VALUES (v_tag)
    RETURNING id INTO v_equipment;

    INSERT INTO room_equipment (room_id, equipment_id, quantity)
    VALUES (v_room, v_equipment, 1);

    INSERT INTO tariffs (name, min_duration_minutes)
    VALUES (v_tag, 60)
    RETURNING id INTO v_tariff;

    INSERT INTO tariff_rates (tariff_id, valid_from, price_multiplier)
    VALUES (v_tariff, CURRENT_TIMESTAMP - INTERVAL '1 day', 1.2)
    RETURNING id INTO v_rate;

    INSERT INTO services (name, base_price)
    VALUES (v_tag, 250)
    RETURNING id INTO v_service;

    v_services := jsonb_build_array(
        jsonb_build_object('service_id', v_service, 'quantity', 2)
    );
    v_duplicate_services := v_services || v_services;

    -- 1. Уникальность пары названия и адреса филиала
    BEGIN
        INSERT INTO branches (name, address)
        VALUES (v_tag, 'Тестовый адрес');
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 01: разрешен дубликат филиала';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'PASS 01: дубликат филиала отклонен';
    END;

    -- 2. Составной ключ в room_equipment
    BEGIN
        INSERT INTO room_equipment (room_id, equipment_id, quantity)
        VALUES (v_room, v_equipment, 2);
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 02: разрешен дубликат оборудования';
    EXCEPTION WHEN unique_violation THEN
        RAISE NOTICE 'PASS 02: составной ключ room_equipment работает';
    END;

    -- 3. CHECK для положительного количества
    BEGIN
        UPDATE room_equipment
        SET quantity = 0
        WHERE room_id = v_room AND equipment_id = v_equipment;
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 03: разрешено нулевое количество';
    EXCEPTION WHEN check_violation THEN
        RAISE NOTICE 'PASS 03: CHECK количества работает';
    END;

    -- 4. Пересечение исторических тарифных ставок
    BEGIN
        INSERT INTO tariff_rates (tariff_id, valid_from, price_multiplier)
        VALUES (v_tariff, CURRENT_TIMESTAMP, 1.3);
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 04: разрешено пересечение тарифов';
    EXCEPTION WHEN exclusion_violation THEN
        RAISE NOTICE 'PASS 04: конфликт тарифных ставок отклонен';
    END;

    -- 5. Рассчитываем и создаем бронь от имени приложения
    v_booking := create_booking(
        v_user, v_room, v_tariff, v_start, v_end, 3, v_services
    );

    SELECT total_amount, status INTO v_total, v_status
    FROM bookings WHERE id = v_booking;

    IF v_total IS DISTINCT FROM 4100::NUMERIC
       OR v_status IS DISTINCT FROM 'pending' THEN
        RAISE EXCEPTION 'FAIL 05: неверная сумма или статус: %, %',
            v_total, v_status;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM booking_services
        WHERE booking_id = v_booking
          AND service_id = v_service
          AND quantity = 2 AND unit_price_at_booking = 250
    ) THEN
        RAISE EXCEPTION 'FAIL 05: услуга не сохранена';
    END IF;

    RAISE NOTICE 'PASS 05: бронь создана на сумму 4100, услуги сохранены';

    -- 6. Превышение вместимости
    BEGIN
        PERFORM create_booking(
            v_user, v_room, v_tariff, v_start + INTERVAL '6 hours',
            v_start + INTERVAL '7 hours', 5
        );
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 06: превышение вместимости разрешено';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Некорректное количество гостей' THEN RAISE; END IF;
        RAISE NOTICE 'PASS 06: превышение вместимости отклонено';
    END;

    -- 7. Запрет двойного бронирования
    BEGIN
        PERFORM create_booking(
            v_user, v_room, v_tariff, v_start + INTERVAL '1 hour',
            v_end + INTERVAL '1 hour', 2
        );
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 07: разрешено двойное бронирование';
    EXCEPTION WHEN exclusion_violation THEN
        RAISE NOTICE 'PASS 07: пересечение бронирований отклонено';
    END;

    -- 8. Запрет ремонта в забронированный период
    BEGIN
        INSERT INTO maintenance_blocks (room_id, starts_at, ends_at, reason)
        VALUES (v_room, v_start, v_end, 'Тест');
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 08: ремонт пересек действующую бронь';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'На этот период существует бронирование' THEN RAISE; END IF;
        RAISE NOTICE 'PASS 08: конфликт ремонта с бронью отклонен';
    END;

    -- 9. Запрет бронирования на время ремонта
    INSERT INTO maintenance_blocks (room_id, starts_at, ends_at, reason)
    VALUES (v_room, v_start + INTERVAL '4 hours',
            v_start + INTERVAL '5 hours', 'Тест ремонта');

    BEGIN
        PERFORM create_booking(
            v_user, v_room, v_tariff, v_start + INTERVAL '4 hours',
            v_start + INTERVAL '5 hours', 2
        );
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 09: бронь на время ремонта разрешена';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Помещение на обслуживании' THEN RAISE; END IF;
        RAISE NOTICE 'PASS 09: бронь на время ремонта отклонена';
    END;

    -- 10. Атомарность создания брони: дубликат услуги вызывает ошибку.
    -- Запись бронирования и первая часть операции должны откатиться.
    SELECT COUNT(*) INTO v_count FROM bookings WHERE room_id = v_room;

    BEGIN
        PERFORM create_booking(
            v_user, v_room, v_tariff, v_start + INTERVAL '6 hours',
            v_start + INTERVAL '7 hours', 2, v_duplicate_services
        );
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 10: разрешены повторные услуги';
    EXCEPTION WHEN unique_violation THEN
        NULL;
    END;

    IF (SELECT COUNT(*) FROM bookings WHERE room_id = v_room) <> v_count THEN
        RAISE EXCEPTION 'FAIL 10: после ошибки осталась частичная бронь';
    END IF;

    RAISE NOTICE 'PASS 10: составной ключ услуг и атомарный откат работают';

    -- 11. Недопустимый переход pending -> completed
    BEGIN
        UPDATE bookings SET status = 'completed' WHERE id = v_booking;
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 11: разрешен неверный переход статуса';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Недопустимый переход статуса' THEN RAISE; END IF;
        RAISE NOTICE 'PASS 11: неверный переход статуса отклонен';
    END;

    -- 12. У приложения нет права напрямую создавать платежи
    BEGIN
        INSERT INTO payments (booking_id, amount, operation_type, status)
        VALUES (v_booking, 4100, 'charge', 'succeeded');
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 12: приложение может создавать платежи напрямую';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS 12: прямое создание платежа запрещено';
    END;

    -- 13. Оплата и подтверждение через серверную функцию
    PERFORM confirm_booking_payment(v_booking);

    IF (SELECT status FROM bookings WHERE id = v_booking)
       IS DISTINCT FROM 'confirmed'
       OR NOT EXISTS (
           SELECT 1 FROM payments
           WHERE booking_id = v_booking AND operation_type = 'charge'
             AND status = 'succeeded' AND amount = 4100
       ) THEN
        RAISE EXCEPTION 'FAIL 13: оплата и подтверждение не согласованы';
    END IF;
    RAISE NOTICE 'PASS 13: оплата и подтверждение выполнены';

    -- 14. Повторная оплата той же брони запрещена
    BEGIN
        PERFORM confirm_booking_payment(v_booking);
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 14: разрешена повторная оплата';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Бронирование не ожидает оплаты' THEN RAISE; END IF;
        RAISE NOTICE 'PASS 14: повторная оплата отклонена';
    END;

    -- 15. Отмена и полный возврат
    PERFORM cancel_booking(v_booking);

    IF (SELECT status FROM bookings WHERE id = v_booking)
       IS DISTINCT FROM 'cancelled'
       OR NOT EXISTS (
           SELECT 1 FROM payments
           WHERE booking_id = v_booking AND operation_type = 'refund'
             AND status = 'succeeded' AND amount = 4100
       )
       OR (SELECT COUNT(*) FROM payments WHERE booking_id = v_booking) <> 2 THEN
        RAISE EXCEPTION 'FAIL 15: отмена или возврат не выполнены';
    END IF;
    RAISE NOTICE 'PASS 15: бронь отменена, полный возврат зарегистрирован';

    -- 16. Приложение не может читать служебный журнал
    BEGIN
        PERFORM 1 FROM audit_log LIMIT 1;
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 16: приложение имеет доступ к аудиту';
    EXCEPTION WHEN insufficient_privilege THEN
        RAISE NOTICE 'PASS 16: доступ приложения к аудиту запрещен';
    END;

    -- Сохраняем ID тестовой брони для проверки аудита от владельца БД.
    PERFORM set_config('coworking.test_booking_id', v_booking::text, true);
END;
$$;

RESET ROLE;

DO $$
DECLARE
    v_booking BIGINT := current_setting('coworking.test_booking_id')::BIGINT;
    v_b bookings%ROWTYPE;
BEGIN
    SELECT * INTO STRICT v_b FROM bookings WHERE id = v_booking;

    -- 17. Триггер вместимости при прямом INSERT от владельца
    BEGIN
        INSERT INTO bookings (
            user_id, room_id, tariff_rate_id,
            starts_at, ends_at, guest_count,
            base_hourly_price_at_booking, total_amount
        )
        VALUES (
            v_b.user_id, v_b.room_id, v_b.tariff_rate_id,
            v_b.starts_at + INTERVAL '10 hours',
            v_b.starts_at + INTERVAL '11 hours',
            5, 1000, 1200
        );
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 17: прямой INSERT обошел проверку вместимости';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Превышена вместимость помещения' THEN RAISE; END IF;
        RAISE NOTICE 'PASS 17: триггер вместимости защищает прямой INSERT';
    END;

    -- 18. Триггер проверки суммы платежа
    BEGIN
        INSERT INTO payments (booking_id, amount, operation_type, status)
        VALUES (v_booking, 1, 'charge', 'pending');
        RAISE EXCEPTION USING ERRCODE = 'P0004',
            MESSAGE = 'FAIL 18: разрешена неверная сумма платежа';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'Сумма платежа не соответствует стоимости' THEN RAISE; END IF;
        RAISE NOTICE 'PASS 18: неверная сумма платежа отклонена';
    END;

    -- 19. Проверка аудита бронирований
    IF (SELECT COUNT(*) FROM audit_log
        WHERE table_name = 'bookings' AND record_id = v_booking) <> 3
       OR NOT EXISTS (
           SELECT 1 FROM audit_log
           WHERE table_name = 'bookings' AND record_id = v_booking
             AND operation = 'INSERT'
             AND new_data->>'status' = 'pending'
       )
       OR NOT EXISTS (
           SELECT 1 FROM audit_log
           WHERE table_name = 'bookings' AND record_id = v_booking
             AND operation = 'UPDATE'
             AND old_data->>'status' = 'pending'
             AND new_data->>'status' = 'confirmed'
       )
       OR NOT EXISTS (
           SELECT 1 FROM audit_log
           WHERE table_name = 'bookings' AND record_id = v_booking
             AND operation = 'UPDATE'
             AND old_data->>'status' = 'confirmed'
             AND new_data->>'status' = 'cancelled'
       ) THEN
        RAISE EXCEPTION 'FAIL 19: неполная история бронирования';
    END IF;
    RAISE NOTICE 'PASS 19: аудит бронирования корректен';

    -- 20. Проверка аудита оплаты и возврата
    IF (SELECT COUNT(*) FROM audit_log
        WHERE table_name = 'payments' AND operation = 'INSERT'
          AND new_data->>'booking_id' = v_booking::TEXT) <> 2
       OR NOT EXISTS (
           SELECT 1 FROM audit_log
           WHERE table_name = 'payments' AND operation = 'INSERT'
             AND new_data->>'booking_id' = v_booking::TEXT
             AND new_data->>'operation_type' = 'charge'
       )
       OR NOT EXISTS (
           SELECT 1 FROM audit_log
           WHERE table_name = 'payments' AND operation = 'INSERT'
             AND new_data->>'booking_id' = v_booking::TEXT
             AND new_data->>'operation_type' = 'refund'
       ) THEN
        RAISE EXCEPTION 'FAIL 20: неполная история платежей';
    END IF;
    RAISE NOTICE 'PASS 20: аудит платежей корректен';

    RAISE NOTICE 'SUCCESS: 20 проверок пройдены';
END;
$$;

-- Удаляем все тестовые данные, включая записи аудита.
ROLLBACK;
