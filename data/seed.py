"""Load the coursework demo dataset using POSTGRES_USER and POSTGRES_PASSWORD.

Run from the repo root: python -m data.seed.
"""

from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from itertools import product
from random import Random
from typing import NamedTuple

from data.database import get_admin_connection


DEMO_PREFIX = "Учебный набор — "
USER_PATTERN = "course-seed-%@coworking.example.test"
BOOKING_COUNT = 600
MOSCOW = timezone(timedelta(hours=3))
FIRST_NAMES = (
    "Александр", "Андрей", "Артём", "Виктор", "Денис", "Дмитрий",
    "Иван", "Илья", "Максим", "Михаил", "Никита", "Сергей",
)
LAST_NAMES = (
    "Алексеев", "Волков", "Козлов", "Кузнецов", "Лебедев",
    "Морозов", "Орлов", "Павлов", "Соколов", "Фёдоров",
)
ROOMS = (
    ("Тихая", 0, 4, 800),
    ("Малая", 0, 6, 950),
    ("Командная", 1, 10, 1400),
    ("Конференц-зал", 2, 18, 2200),
)
BRANCHES = (
    ("Север", "Демонстрационный адрес, корпус 1"),
    ("Центр", "Демонстрационный адрес, корпус 2"),
    ("Юг", "Демонстрационный адрес, корпус 3"),
)
TARIFFS = (
    ("Стандарт", 60, Decimal("1.00"), Decimal("1.10")),
    ("Для резидентов", 60, Decimal("0.85"), Decimal("0.90")),
    ("Длительная встреча", 120, Decimal("0.92"), Decimal("0.95")),
)
SERVICES = (("Кофе-сет", 450), ("Запись встречи", 650), ("Печать", 80), ("Вода", 100))
MONEY_QUANTUM = Decimal("0.01")


class Room(NamedTuple):
    id: int
    capacity: int
    hourly_price: int


def insert_ids(cursor, statement, rows):
    cursor.executemany(statement, rows, returning=True)
    ids = []
    for _ in rows:
        ids.append(cursor.fetchone()["id"])
        cursor.nextset()
    return ids


def seed_catalog(cursor, now):
    today = now.date()
    active_since = datetime.combine(today - timedelta(days=100), time.min, MOSCOW)
    rate_change = datetime.combine(today - timedelta(days=21), time.min, MOSCOW)
    user_ids = insert_ids(
        cursor,
        """
        INSERT INTO public.users (full_name, email, password_hash, is_active, created_at)
        VALUES (%s, %s, 'seed-only-login-disabled', false, %s) RETURNING id
        """,
        [(f"{first} {last}", f"course-seed-{number:03}@coworking.example.test", active_since)
         for number, (first, last) in enumerate(product(FIRST_NAMES, LAST_NAMES), 1)],
    )
    branch_ids = insert_ids(
        cursor, "INSERT INTO public.branches (name, address) VALUES (%s, %s) RETURNING id",
        [(DEMO_PREFIX + name, address) for name, address in BRANCHES],
    )
    room_type_ids = insert_ids(
        cursor, "INSERT INTO public.room_types (name) VALUES (%s) RETURNING id",
        [(DEMO_PREFIX + name,) for name in ("Переговорная", "Командная", "Конференц-зал")],
    )
    room_rows = [
        (branch_id, room_type_ids[type_index], name, capacity, hourly_price)
        for branch_id in branch_ids for name, type_index, capacity, hourly_price in ROOMS
    ]
    room_ids = insert_ids(
        cursor,
        """
        INSERT INTO public.rooms (branch_id, room_type_id, name, capacity, base_hourly_price)
        VALUES (%s, %s, %s, %s, %s) RETURNING id
        """,
        room_rows,
    )
    rooms = [
        Room(room_id, row[3], row[4])
        for room_id, row in zip(room_ids, room_rows, strict=True)
    ]
    equipment_ids = insert_ids(
        cursor, "INSERT INTO public.equipment (name) VALUES (%s) RETURNING id",
        [(DEMO_PREFIX + name,) for name in ("Дисплей", "Флипчарт", "Видеокамера")],
    )
    cursor.executemany(
        "INSERT INTO public.room_equipment (room_id, equipment_id, quantity) VALUES (%s, %s, 1)",
        [(room.id, equipment_id) for room in rooms
         for equipment_id in (equipment_ids[0], equipment_ids[1 if room.capacity <= 6 else 2])],
    )
    maintenance_start = datetime.combine(today + timedelta(days=3), time(19), MOSCOW)
    cursor.executemany(
        """
        INSERT INTO public.maintenance_blocks (room_id, starts_at, ends_at, reason)
        VALUES (%s, %s, %s, %s)
        """,
        [(room.id, maintenance_start, maintenance_start + timedelta(hours=2),
          "Плановая проверка оборудования") for room in rooms],
    )
    tariff_ids = insert_ids(
        cursor,
        "INSERT INTO public.tariffs (name, min_duration_minutes) VALUES (%s, %s) RETURNING id",
        [(DEMO_PREFIX + name, minimum) for name, minimum, _, _ in TARIFFS],
    )
    tariffs = []
    for tariff_id, (_, minimum, old_multiplier, current_multiplier) in zip(
        tariff_ids, TARIFFS, strict=True
    ):
        old_id, current_id = insert_ids(
            cursor,
            """
            INSERT INTO public.tariff_rates (tariff_id, valid_from, valid_until, price_multiplier)
            VALUES (%s, %s, %s, %s) RETURNING id
            """,
            [(tariff_id, active_since, rate_change, old_multiplier),
             (tariff_id, rate_change, None, current_multiplier)],
        )
        tariffs.append((minimum, (old_id, old_multiplier), (current_id, current_multiplier)))
    service_ids = insert_ids(
        cursor, "INSERT INTO public.services (name, base_price) VALUES (%s, %s) RETURNING id",
        [(DEMO_PREFIX + name, price) for name, price in SERVICES],
    )
    services = [(service_id, price) for service_id, (_, price) in zip(service_ids, SERVICES, strict=True)]
    return user_ids, rooms, tariffs, rate_change, services


def booking_payments(rng, status, total, created_at):
    charge_at = created_at + timedelta(minutes=10)
    if status in ("completed", "confirmed"):
        return [(total, "charge", "succeeded", charge_at)]
    if status == "cancelled" and rng.random() < 0.45:
        return [
            (total, "charge", "succeeded", charge_at),
            (total, "refund", "succeeded", charge_at + timedelta(minutes=30)),
        ]
    if status == "pending" and rng.random() < 0.25:
        return [(total, "charge", "failed", charge_at)]
    return []


def apply_booking_lifecycle(cursor, booking_ids, final_statuses, payments_by_booking):
    charges, refunds, paid_bookings = [], [], []
    for booking_id, payments in zip(booking_ids, payments_by_booking, strict=True):
        for payment in payments:
            _, operation, status, _ = payment
            if operation == "charge":
                charges.append((booking_id, *payment))
                if status == "succeeded":
                    paid_bookings.append((booking_id,))
            else:
                refunds.append((booking_id, *payment))

    # Keep the historical payment timestamps while exercising the database triggers.
    insert_payment = """
        INSERT INTO public.payments (booking_id, amount, operation_type, status, created_at)
        VALUES (%s, %s, %s, %s, %s)
    """
    cursor.executemany(insert_payment, charges)
    cursor.executemany(
        "UPDATE public.bookings SET status = 'confirmed' WHERE id = %s",
        paid_bookings,
    )
    cursor.executemany(insert_payment, refunds)
    cursor.executemany(
        "UPDATE public.bookings SET status = %s WHERE id = %s",
        [(status, booking_id)
         for booking_id, status in zip(booking_ids, final_statuses, strict=True)
         if status in ("completed", "cancelled")],
    )


def seed_bookings(cursor, now, catalog):
    user_ids, rooms, tariffs, rate_change, services = catalog
    today = now.date()
    rng = Random(2026)
    available_slots = [
        (room, datetime.combine(today + timedelta(days=day), time(hour), MOSCOW))
        for day in range(-49, 22) if day != 0
        for room in rooms for hour in (9, 11, 13, 15, 17)
    ]
    bookings, extras_by_booking, payments_by_booking = [], [], []
    final_statuses = []
    for index, (room, starts_at) in enumerate(rng.sample(available_slots, BOOKING_COUNT)):
        minimum, old_rate, current_rate = rng.choice(tariffs)
        rate_id, multiplier = old_rate if starts_at < rate_change else current_rate
        duration = rng.choice([minutes for minutes in (60, 90, 120) if minutes >= minimum])
        ends_at = starts_at + timedelta(minutes=duration)
        if starts_at < now:
            status = rng.choices(("completed", "cancelled"), weights=(9, 1))[0]
        else:
            status = rng.choices(("confirmed", "pending", "cancelled"), weights=(6, 3, 1))[0]
        created_at = min(
            starts_at - timedelta(days=rng.randint(1, 12)),
            now - timedelta(hours=2),
        )
        service_count = int(index % 2 == 0) + int(index % 10 == 0)
        extras = [
            (service_id, rng.randint(1, 2), price)
            for service_id, price in rng.sample(services, service_count)
        ]
        room_cost = (
            Decimal(room.hourly_price) * duration * multiplier / 60
        ).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
        total = room_cost + sum(quantity * price for _, quantity, price in extras)
        bookings.append(
            (rng.choice(user_ids), room.id, rate_id, starts_at, ends_at,
             rng.randint(1, room.capacity), room.hourly_price, total, created_at)
        )
        final_statuses.append(status)
        extras_by_booking.append(extras)
        payments_by_booking.append(booking_payments(rng, status, total, created_at))

    booking_ids = insert_ids(
        cursor,
        """
        INSERT INTO public.bookings (
            user_id, room_id, tariff_rate_id, starts_at, ends_at, guest_count,
            status, base_hourly_price_at_booking, total_amount, created_at
        ) VALUES (%s, %s, %s, %s, %s, %s, 'pending', %s, %s, %s)
        RETURNING id
        """,
        bookings,
    )
    cursor.executemany(
        """
        INSERT INTO public.booking_services (
            booking_id, service_id, quantity, unit_price_at_booking
        ) VALUES (%s, %s, %s, %s)
        """,
        [(booking_id, *extra)
         for booking_id, extras in zip(booking_ids, extras_by_booking, strict=True)
         for extra in extras],
    )
    apply_booking_lifecycle(cursor, booking_ids, final_statuses, payments_by_booking)


def seed_counts(cursor):
    prefix = DEMO_PREFIX + "%"
    cursor.execute(
        """
        WITH seed_users AS (
            SELECT id FROM public.users WHERE email LIKE %(email)s
        ), seed_branches AS (
            SELECT id FROM public.branches WHERE name LIKE %(prefix)s
        ), seed_rooms AS (
            SELECT id FROM public.rooms WHERE branch_id IN (SELECT id FROM seed_branches)
        ), seed_tariffs AS (
            SELECT id FROM public.tariffs WHERE name LIKE %(prefix)s
        ), seed_bookings AS (
            SELECT id FROM public.bookings
            WHERE user_id IN (SELECT id FROM seed_users)
              AND room_id IN (SELECT id FROM seed_rooms)
        )
        SELECT
            (SELECT count(*) FROM seed_users) AS users,
            (SELECT count(*) FROM seed_branches) AS branches,
            (SELECT count(*) FROM public.room_types WHERE name LIKE %(prefix)s) AS room_types,
            (SELECT count(*) FROM seed_rooms) AS rooms,
            (SELECT count(*) FROM public.equipment WHERE name LIKE %(prefix)s) AS equipment,
            (SELECT count(*) FROM public.room_equipment WHERE room_id IN (SELECT id FROM seed_rooms)) AS room_equipment,
            (SELECT count(*) FROM public.maintenance_blocks WHERE room_id IN (SELECT id FROM seed_rooms)) AS maintenance_blocks,
            (SELECT count(*) FROM seed_tariffs) AS tariffs,
            (SELECT count(*) FROM public.tariff_rates WHERE tariff_id IN (SELECT id FROM seed_tariffs)) AS tariff_rates,
            (SELECT count(*) FROM seed_bookings) AS bookings,
            (SELECT count(*) FROM public.services WHERE name LIKE %(prefix)s) AS services,
            (SELECT count(*) FROM public.booking_services WHERE booking_id IN (SELECT id FROM seed_bookings)) AS booking_services,
            (SELECT count(*) FROM public.payments WHERE booking_id IN (SELECT id FROM seed_bookings)) AS payments
        """,
        {"email": USER_PATTERN, "prefix": prefix},
    )
    return cursor.fetchone()


def main():
    with get_admin_connection() as connection, connection.cursor() as cursor:
        database_name = connection.info.dbname
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext('data.seed.coursework'), 1)"
        )
        before = seed_counts(cursor)
        loaded = not any(before.values())
        if loaded:
            cursor.execute("SELECT CURRENT_TIMESTAMP AS now")
            now = cursor.fetchone()["now"].astimezone(MOSCOW)
            catalog = seed_catalog(cursor, now)
            seed_bookings(cursor, now, catalog)

        counts = seed_counts(cursor)
        operational_total = sum(counts[table] for table in
                                ("users", "bookings", "booking_services", "payments"))
        if (counts["users"] != len(FIRST_NAMES) * len(LAST_NAMES)
                or counts["rooms"] != len(BRANCHES) * len(ROOMS)
                or counts["bookings"] != BOOKING_COUNT
                or operational_total < 1000):
            raise RuntimeError(f"Unexpected or incomplete demo dataset: {counts}")

    print(f"Database: {database_name}")
    print("Seed inserted." if loaded else "Seed already present.")
    for table, count in counts.items():
        print(f"{table}: {count}")
    print(f"Operational rows (users, bookings, booking_services, payments): {operational_total}")
    print(f"Total seed rows: {sum(counts.values())}")


if __name__ == "__main__":
    main()
