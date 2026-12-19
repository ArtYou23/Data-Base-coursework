BEGIN;

-- Создание роли приложения
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'coworking_app'
    ) THEN
        CREATE ROLE coworking_app LOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;

    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO coworking_app',
        current_database()
    );
END;
$$;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO coworking_app;

-- Чтение предметных данных
GRANT SELECT ON
    users, branches, room_types, rooms,
    equipment, room_equipment, maintenance_blocks,
    tariffs, tariff_rates, bookings,
    services, booking_services, payments
TO coworking_app;

-- Управление справочниками
GRANT INSERT, UPDATE, DELETE ON
    users, branches, room_types, rooms,
    equipment, room_equipment, maintenance_blocks,
    tariffs, services
TO coworking_app;

-- Управление историей тарифных ставок
GRANT INSERT, DELETE ON tariff_rates TO coworking_app;
GRANT UPDATE (valid_until) ON tariff_rates TO coworking_app;

-- Запрет прямого изменения бронирований и платежей
REVOKE INSERT, UPDATE, DELETE ON
    bookings, booking_services, payments
FROM coworking_app;

-- Завершение бронирования с проверкой триггером
GRANT UPDATE (status) ON bookings TO coworking_app;

-- Журнал аудита недоступен приложению
REVOKE ALL ON audit_log FROM coworking_app, PUBLIC;

-- Доступ к необходимым последовательностям
GRANT USAGE ON SEQUENCE
    users_id_seq,
    branches_id_seq,
    room_types_id_seq,
    rooms_id_seq,
    equipment_id_seq,
    maintenance_blocks_id_seq,
    tariffs_id_seq,
    tariff_rates_id_seq,
    services_id_seq
TO coworking_app;

-- Бизнес-функции выполняются с правами владельца
ALTER FUNCTION create_booking(
    BIGINT, BIGINT, BIGINT, TIMESTAMPTZ,
    TIMESTAMPTZ, INTEGER, JSONB
) SECURITY DEFINER;

ALTER FUNCTION confirm_booking_payment(BIGINT)
SECURITY DEFINER;

ALTER FUNCTION cancel_booking(BIGINT)
SECURITY DEFINER;

-- Фиксированный путь поиска объектов
ALTER FUNCTION create_booking(
    BIGINT, BIGINT, BIGINT, TIMESTAMPTZ,
    TIMESTAMPTZ, INTEGER, JSONB
) SET search_path TO pg_catalog, public, pg_temp;

ALTER FUNCTION confirm_booking_payment(BIGINT)
SET search_path TO pg_catalog, public, pg_temp;

ALTER FUNCTION cancel_booking(BIGINT)
SET search_path TO pg_catalog, public, pg_temp;

-- Доступ к функциям только для нужной роли
REVOKE EXECUTE ON FUNCTION
    calculate_booking_cost(
        NUMERIC, TIMESTAMPTZ, TIMESTAMPTZ, NUMERIC, NUMERIC
    ),
    create_booking(
        BIGINT, BIGINT, BIGINT, TIMESTAMPTZ,
        TIMESTAMPTZ, INTEGER, JSONB
    ),
    confirm_booking_payment(BIGINT),
    cancel_booking(BIGINT)
FROM PUBLIC;

GRANT EXECUTE ON FUNCTION
    calculate_booking_cost(
        NUMERIC, TIMESTAMPTZ, TIMESTAMPTZ, NUMERIC, NUMERIC
    ),
    create_booking(
        BIGINT, BIGINT, BIGINT, TIMESTAMPTZ,
        TIMESTAMPTZ, INTEGER, JSONB
    ),
    confirm_booking_payment(BIGINT),
    cancel_booking(BIGINT)
TO coworking_app;

-- Доступ приложения к изменению интервала бронирования
REVOKE EXECUTE ON FUNCTION public.reschedule_booking(
    BIGINT, TIMESTAMPTZ, TIMESTAMPTZ
) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.reschedule_booking(
    BIGINT, TIMESTAMPTZ, TIMESTAMPTZ
) TO coworking_app;

COMMIT;
