BEGIN;

-- Запрет пересечения технических блокировок одной комнаты
ALTER TABLE maintenance_blocks
ADD CONSTRAINT maintenance_blocks_no_overlap
EXCLUDE USING gist (
    room_id WITH =,
    tstzrange(starts_at, ends_at, '[)') WITH &&
);

-- Только одна успешная оплата на бронирование
CREATE UNIQUE INDEX payments_unique_charge
ON payments (booking_id)
WHERE operation_type = 'charge'
    AND status = 'succeeded';

-- Только один успешный возврат на бронирование
CREATE UNIQUE INDEX payments_unique_refund
ON payments (booking_id)
WHERE operation_type = 'refund'
    AND status = 'succeeded';

-- Уникальность email без учета регистра
CREATE UNIQUE INDEX users_email_lower_unique
ON users (LOWER(email));

-- Запрет пустого имени пользователя
ALTER TABLE users
ADD CONSTRAINT users_full_name_not_empty
CHECK (TRIM(full_name) <> '');

-- Запрет пустого названия помещения
ALTER TABLE rooms
ADD CONSTRAINT rooms_name_not_empty
CHECK (TRIM(name) <> '');

-- Обязательная причина технической блокировки
ALTER TABLE maintenance_blocks
ADD CONSTRAINT maintenance_reason_not_empty
CHECK (TRIM(reason) <> '');

COMMIT;