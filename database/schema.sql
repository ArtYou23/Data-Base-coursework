
BEGIN;

-- Расширение для проверки пересечения интервалов
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- 1. Пользователи
CREATE TABLE users (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name VARCHAR(150) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'client'
        CHECK (role IN ('client', 'admin', 'manager')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2. Филиалы
CREATE TABLE branches (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    address VARCHAR(255) NOT NULL,
    time_zone VARCHAR(64) NOT NULL DEFAULT 'Europe/Moscow'
);

-- 3. Типы переговорных
CREATE TABLE room_types (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(80) NOT NULL UNIQUE,
    description TEXT
);

-- 4. Переговорные помещения
CREATE TABLE rooms (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    branch_id BIGINT NOT NULL
        REFERENCES branches(id) ON DELETE RESTRICT,
    room_type_id BIGINT NOT NULL
        REFERENCES room_types(id) ON DELETE RESTRICT,
    name VARCHAR(100) NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    base_hourly_price NUMERIC(10,2) NOT NULL
        CHECK (base_hourly_price > 0),
    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'inactive')),
    UNIQUE (branch_id, name)
);

-- 5. Оборудование
CREATE TABLE equipment (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    unit VARCHAR(20) NOT NULL DEFAULT 'шт.'
);

-- 6. Оснащение переговорных
CREATE TABLE room_equipment (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_id BIGINT NOT NULL
        REFERENCES rooms(id) ON DELETE CASCADE,
    equipment_id BIGINT NOT NULL
        REFERENCES equipment(id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    UNIQUE (room_id, equipment_id)
);

-- 7. Технические блокировки помещений
CREATE TABLE maintenance_blocks (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_id BIGINT NOT NULL
        REFERENCES rooms(id) ON DELETE RESTRICT,
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL,
    reason VARCHAR(255) NOT NULL,
    CHECK (ends_at > starts_at)
);

-- 8. Тарифные планы
CREATE TABLE tariffs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    min_duration_minutes INTEGER NOT NULL
        CHECK (min_duration_minutes > 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

-- 9. История тарифных ставок
CREATE TABLE tariff_rates (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tariff_id BIGINT NOT NULL
        REFERENCES tariffs(id) ON DELETE RESTRICT,
    valid_from TIMESTAMPTZ NOT NULL,
    valid_until TIMESTAMPTZ,
    price_multiplier NUMERIC(8,3) NOT NULL
        CHECK (price_multiplier > 0),

    CHECK (
        valid_until IS NULL
        OR valid_until > valid_from
    ),

    -- Запрет пересечения периодов одного тарифа
    CONSTRAINT tariff_rates_no_overlap
        EXCLUDE USING gist (
            tariff_id WITH =,
            tstzrange(valid_from, valid_until, '[)') WITH &&
        )
);

-- 10. Бронирования
CREATE TABLE bookings (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL
        REFERENCES users(id) ON DELETE RESTRICT,
    room_id BIGINT NOT NULL
        REFERENCES rooms(id) ON DELETE RESTRICT,
    tariff_rate_id BIGINT NOT NULL
        REFERENCES tariff_rates(id) ON DELETE RESTRICT,
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL,
    guest_count INTEGER NOT NULL CHECK (guest_count > 0),
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (
            status IN (
                'pending',
                'confirmed',
                'cancelled',
                'completed'
            )
        ),
    base_hourly_price_at_booking NUMERIC(10,2) NOT NULL
        CHECK (base_hourly_price_at_booking > 0),
    total_amount NUMERIC(12,2) NOT NULL
        CHECK (total_amount > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CHECK (ends_at > starts_at),

    -- Запрет двойного бронирования помещения
    CONSTRAINT bookings_no_overlap
        EXCLUDE USING gist (
            room_id WITH =,
            tstzrange(starts_at, ends_at, '[)') WITH &&
        )
        WHERE (status <> 'cancelled')
);

-- 11. Дополнительные услуги
CREATE TABLE services (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(120) NOT NULL UNIQUE,
    base_price NUMERIC(10,2) NOT NULL CHECK (base_price >= 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

-- 12. Услуги бронирования
CREATE TABLE booking_services (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL
        REFERENCES bookings(id) ON DELETE CASCADE,
    service_id BIGINT NOT NULL
        REFERENCES services(id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL DEFAULT 1
        CHECK (quantity > 0),
    unit_price_at_booking NUMERIC(10,2) NOT NULL
        CHECK (unit_price_at_booking >= 0),
    UNIQUE (booking_id, service_id)
);

-- 13. Платежи и возвраты
CREATE TABLE payments (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL
        REFERENCES bookings(id) ON DELETE RESTRICT,
    amount NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    operation_type VARCHAR(20) NOT NULL
        CHECK (operation_type IN ('charge', 'refund')),
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'succeeded', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 14. Журнал аудита
CREATE TABLE audit_log (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    table_name VARCHAR(63) NOT NULL,
    record_id BIGINT NOT NULL,
    operation VARCHAR(6) NOT NULL
        CHECK (operation IN ('INSERT', 'UPDATE', 'DELETE')),
    old_data JSONB,
    new_data JSONB,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CHECK (
        (operation = 'INSERT'
            AND old_data IS NULL
            AND new_data IS NOT NULL)
        OR
        (operation = 'UPDATE'
            AND old_data IS NOT NULL
            AND new_data IS NOT NULL)
        OR
        (operation = 'DELETE'
            AND old_data IS NOT NULL
            AND new_data IS NULL)
    )
);

COMMIT;
