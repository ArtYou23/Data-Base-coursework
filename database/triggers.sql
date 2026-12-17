BEGIN;

-- 1. Проверка доступности и вместимости помещения
CREATE OR REPLACE FUNCTION check_booking_room()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_room rooms%ROWTYPE;
BEGIN
    SELECT * INTO v_room
    FROM rooms
    WHERE id = NEW.room_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Помещение не найдено';
    END IF;

    IF NEW.status <> 'cancelled' THEN
        IF NEW.guest_count > v_room.capacity THEN
            RAISE EXCEPTION 'Превышена вместимость помещения';
        END IF;

        IF v_room.status <> 'active' THEN
            RAISE EXCEPTION 'Помещение недоступно';
        END IF;

        IF EXISTS (
            SELECT 1 FROM maintenance_blocks
            WHERE room_id = NEW.room_id
              AND starts_at < NEW.ends_at
              AND ends_at > NEW.starts_at
        ) THEN
            RAISE EXCEPTION 'Помещение на обслуживании';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER bookings_check_room
BEFORE INSERT OR UPDATE OF room_id, starts_at, ends_at, guest_count
ON bookings
FOR EACH ROW
EXECUTE FUNCTION check_booking_room();


-- 2. Проверка технических блокировок
CREATE OR REPLACE FUNCTION check_maintenance_bookings()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM 1 FROM rooms
    WHERE id = NEW.room_id
    FOR UPDATE;

    IF EXISTS (
        SELECT 1 FROM bookings
        WHERE room_id = NEW.room_id
          AND status <> 'cancelled'
          AND starts_at < NEW.ends_at
          AND ends_at > NEW.starts_at
    ) THEN
        RAISE EXCEPTION 'На этот период существует бронирование';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER maintenance_check_bookings
BEFORE INSERT OR UPDATE OF room_id, starts_at, ends_at
ON maintenance_blocks
FOR EACH ROW
EXECUTE FUNCTION check_maintenance_bookings();


-- 3. Контроль статусов бронирования
CREATE OR REPLACE FUNCTION check_booking_status()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' THEN
            RAISE EXCEPTION 'Новая бронь должна ожидать оплаты';
        END IF;
        RETURN NEW;
    END IF;

    IF NEW.total_amount IS DISTINCT FROM OLD.total_amount
       AND EXISTS (
           SELECT 1 FROM payments
           WHERE booking_id = OLD.id
             AND status IN ('pending', 'succeeded')
       ) THEN
        RAISE EXCEPTION 'Нельзя изменить сумму после начала оплаты';
    END IF;

    IF OLD.status = NEW.status THEN
        RETURN NEW;
    END IF;

    IF NOT (
        (OLD.status = 'pending'
            AND NEW.status IN ('confirmed', 'cancelled'))
        OR
        (OLD.status = 'confirmed'
            AND NEW.status IN ('completed', 'cancelled'))
    ) THEN
        RAISE EXCEPTION 'Недопустимый переход статуса';
    END IF;

    IF NEW.status = 'confirmed' AND NOT EXISTS (
        SELECT 1 FROM payments
        WHERE booking_id = OLD.id
          AND operation_type = 'charge'
          AND status = 'succeeded'
          AND amount = NEW.total_amount
    ) THEN
        RAISE EXCEPTION 'Бронирование не оплачено';
    END IF;

    IF NEW.status = 'cancelled' AND EXISTS (
        SELECT 1 FROM payments
        WHERE booking_id = OLD.id
          AND operation_type = 'charge'
          AND status = 'succeeded'
    ) AND NOT EXISTS (
        SELECT 1 FROM payments
        WHERE booking_id = OLD.id
          AND operation_type = 'refund'
          AND status = 'succeeded'
    ) THEN
        RAISE EXCEPTION 'Необходимо вернуть оплату';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER bookings_check_status
BEFORE INSERT OR UPDATE OF status, total_amount
ON bookings
FOR EACH ROW
EXECUTE FUNCTION check_booking_status();


-- 4. Проверка платежных операций
CREATE OR REPLACE FUNCTION check_payment()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_booking bookings%ROWTYPE;
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status = 'succeeded' THEN
            RAISE EXCEPTION 'Успешный платеж нельзя удалить';
        END IF;
        RETURN OLD;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        IF NEW.booking_id IS DISTINCT FROM OLD.booking_id
           OR NEW.amount IS DISTINCT FROM OLD.amount
           OR NEW.operation_type IS DISTINCT FROM OLD.operation_type
           OR (OLD.status <> 'pending'
               AND NEW.status IS DISTINCT FROM OLD.status) THEN
            RAISE EXCEPTION 'Недопустимое изменение платежа';
        END IF;

        IF NEW.status = OLD.status THEN
            RETURN NEW;
        END IF;
    END IF;

    SELECT * INTO v_booking
    FROM bookings
    WHERE id = NEW.booking_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Бронирование не найдено';
    END IF;

    IF NEW.amount <> v_booking.total_amount THEN
        RAISE EXCEPTION 'Сумма платежа не соответствует стоимости';
    END IF;

    IF NEW.operation_type = 'charge'
       AND v_booking.status <> 'pending' THEN
        RAISE EXCEPTION 'Бронирование не ожидает оплаты';
    END IF;

    IF NEW.operation_type = 'refund' THEN
        IF v_booking.status NOT IN ('pending', 'confirmed')
           OR NOT EXISTS (
               SELECT 1 FROM payments
               WHERE booking_id = NEW.booking_id
                 AND operation_type = 'charge'
                 AND status = 'succeeded'
           ) THEN
            RAISE EXCEPTION 'Возврат невозможен';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER payments_check
BEFORE INSERT OR UPDATE OR DELETE
ON payments
FOR EACH ROW
EXECUTE FUNCTION check_payment();


-- 5. Общая функция аудита
CREATE OR REPLACE FUNCTION write_audit_log()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO public.audit_log (
            table_name, record_id, operation, new_data
        )
        VALUES (
            TG_TABLE_NAME, NEW.id, TG_OP, to_jsonb(NEW)
        );

    ELSIF TG_OP = 'UPDATE' THEN
        INSERT INTO public.audit_log (
            table_name, record_id, operation,
            old_data, new_data
        )
        VALUES (
            TG_TABLE_NAME, NEW.id, TG_OP,
            to_jsonb(OLD), to_jsonb(NEW)
        );

    ELSIF TG_OP = 'DELETE' THEN
        INSERT INTO public.audit_log (
            table_name, record_id, operation, old_data
        )
        VALUES (
            TG_TABLE_NAME, OLD.id, TG_OP, to_jsonb(OLD)
        );
    END IF;

    RETURN NULL;
END;
$$;

CREATE TRIGGER bookings_audit
AFTER INSERT OR UPDATE OR DELETE
ON bookings
FOR EACH ROW
EXECUTE FUNCTION write_audit_log();

CREATE TRIGGER payments_audit
AFTER INSERT OR UPDATE OR DELETE
ON payments
FOR EACH ROW
EXECUTE FUNCTION write_audit_log();

COMMIT;