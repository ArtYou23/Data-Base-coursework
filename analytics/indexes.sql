-- Активность клиентов (#5). Частичный индекс покрывает группировку по клиенту
-- и сумму завершённых броней.
CREATE INDEX IF NOT EXISTS bookings_completed_user_idx
    ON public.bookings (user_id) INCLUDE (total_amount)
    WHERE status = 'completed';

-- Ближайшие подтверждённые брони (#6). По комнате и верхней границе начала
-- интервала. Окончание и ID нужны для обрезки интервала и подсчёта.
CREATE INDEX IF NOT EXISTS bookings_confirmed_room_start_idx
    ON public.bookings (room_id, starts_at) INCLUDE (ends_at, id)
    WHERE status = 'confirmed';

-- Пиковые часы встреч (#8). По комнате и диапазону локальных дат.
CREATE INDEX IF NOT EXISTS bookings_completed_room_start_idx
    ON public.bookings (room_id, starts_at)
    WHERE status = 'completed';
