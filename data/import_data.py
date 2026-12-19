"""Load generated JSONL in batches using the database owner's POSTGRES_* settings.

Run from the repo root: python -m data.import_data path/to/load.jsonl
"""

import argparse
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from hashlib import file_digest
from io import TextIOWrapper
from itertools import batched
import json
from pathlib import Path
from random import Random
from typing import NamedTuple

import psycopg

from data.database import get_admin_connection
from data.generate import (
    BRANCH_COUNT,
    DURATIONS,
    FORMAT_VERSION,
    FUTURE_DAYS,
    HISTORY_DAYS,
    MOSCOW,
    ROOM_COUNT,
    ROOMS_PER_BRANCH,
    ROOM_TYPES,
    SERVICES,
    TARIFFS,
    TOTAL_SLOTS,
    USER_COUNT,
    BookingRecord,
    room_spec,
    slot_start,
)
from data.seed import (
    FIRST_NAMES,
    LAST_NAMES,
    MONEY_QUANTUM,
    apply_booking_lifecycle,
    booking_payments,
    insert_ids,
)


FIELD_RANGES = {
    "slot": (0, TOTAL_SLOTS - 1),
    "user": (0, USER_COUNT - 1),
    "tariff": (0, len(TARIFFS) - 1),
    "guests": (1, max(room_spec(room)[2] for room in range(ROOM_COUNT))),
    "service": (-1, len(SERVICES) - 1),
    "quantity": (0, 3),
    "lead_days": (1, 21),
}


class Catalog(NamedTuple):
    users: list[int]
    rooms: list[int]
    rates: list[tuple[int, int]]
    services: list[int]


def read_manifest(source):
    try:
        meta = json.loads(source.readline())
        count, seed, raw_date = meta["booking_count"], meta["seed"], meta["as_of"]
        if (meta["version"] != FORMAT_VERSION or type(count) is not int
                or not 1 <= count <= TOTAL_SLOTS or type(seed) is not int):
            raise ValueError("unsupported format or invalid count/seed")
        as_of = date.fromisoformat(raw_date)
        as_of - timedelta(days=HISTORY_DAYS + 30)
        as_of + timedelta(days=FUTURE_DAYS)
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"invalid manifest on line 1: {error}") from error
    return count, seed, as_of


def read_bookings(source, count, as_of):
    seen = set()
    for line_number, line in enumerate(source, start=2):
        if line_number > count + 1:
            raise ValueError(f"line {line_number}: more bookings than declared in manifest")
        try:
            row = BookingRecord(**json.loads(line))
            for name, (low, high) in FIELD_RANGES.items():
                value = getattr(row, name)
                if type(value) is not int or not low <= value <= high:
                    raise ValueError(f"invalid {name}")
            if row.slot in seen:
                raise ValueError("duplicate room/time slot")
            room, starts_at = slot_start(row.slot, as_of)
            if row.guests > room_spec(room)[2]:
                raise ValueError("guest count exceeds room capacity")
            if type(row.duration) is not int or row.duration not in DURATIONS or row.duration < TARIFFS[row.tariff][1]:
                raise ValueError("invalid booking duration for tariff")
            if (row.service == -1) != (row.quantity == 0):
                raise ValueError("service and quantity do not match")
            if row.final_status not in ("pending", "confirmed", "cancelled", "completed"):
                raise ValueError("unknown final status")
            if row.final_status == "completed" and starts_at.date() >= as_of:
                raise ValueError("a completed booking must fall before the reference date")
        except (TypeError, ValueError) as error:
            raise ValueError(f"line {line_number}: {error}") from error
        seen.add(row.slot)
        yield row
    if len(seen) != count:
        raise ValueError(f"expected {count:,} bookings, found {len(seen):,}")


def create_catalog(cursor, tag, prefix, as_of, rate_change):
    valid_from = datetime.combine(as_of - timedelta(days=HISTORY_DAYS + 30), time.min, MOSCOW)
    branches = insert_ids(
        cursor, "INSERT INTO public.branches (name, address) VALUES (%s, %s) RETURNING id",
        [(f"{prefix}{index + 1:02}", f"Тестовый адрес, корпус {index + 1}") for index in range(BRANCH_COUNT)],
    )
    room_types = insert_ids(
        cursor, "INSERT INTO public.room_types (name) VALUES (%s) RETURNING id",
        [(prefix + name,) for name in ROOM_TYPES],
    )
    rooms = []
    for room in range(ROOM_COUNT):
        name, kind, capacity, price = room_spec(room)
        branch_index, room_in_branch = divmod(room, ROOMS_PER_BRANCH)
        rooms.append((branches[branch_index], room_types[kind], f"{name} {room_in_branch + 1:02}", capacity, price))
    room_ids = insert_ids(
        cursor,
        """
        INSERT INTO public.rooms (branch_id, room_type_id, name, capacity, base_hourly_price)
        VALUES (%s, %s, %s, %s, %s) RETURNING id
        """,
        rooms,
    )
    users = insert_ids(
        cursor,
        """
        INSERT INTO public.users (full_name, email, password_hash, is_active, created_at)
        VALUES (%s, %s, 'load-only', false, %s) RETURNING id
        """,
        [(f"{FIRST_NAMES[index % len(FIRST_NAMES)]} {LAST_NAMES[(index // len(FIRST_NAMES)) % len(LAST_NAMES)]}",
          f"{tag}-{index + 1:05}@load.example.test", valid_from)
         for index in range(USER_COUNT)],
    )
    tariff_ids = insert_ids(
        cursor, "INSERT INTO public.tariffs (name, min_duration_minutes) VALUES (%s, %s) RETURNING id",
        [(prefix + name, minimum) for name, minimum, _, _ in TARIFFS],
    )
    rates = []
    for tariff_id, (_, _, old_multiplier, new_multiplier) in zip(tariff_ids, TARIFFS, strict=True):
        previous, current = insert_ids(
            cursor,
            """
            INSERT INTO public.tariff_rates (tariff_id, valid_from, valid_until, price_multiplier)
            VALUES (%s, %s, %s, %s) RETURNING id
            """,
            [(tariff_id, valid_from, rate_change, old_multiplier),
             (tariff_id, rate_change, None, new_multiplier)],
        )
        rates.append((previous, current))
    services = insert_ids(
        cursor, "INSERT INTO public.services (name, base_price) VALUES (%s, %s) RETURNING id",
        [(prefix + name, price) for name, price in SERVICES],
    )
    return Catalog(users, room_ids, rates, services)


def import_batch(cursor, records, catalog, as_of, rate_change, payment_rng):
    anchor = datetime.combine(as_of, time.min, MOSCOW)
    bookings, services, statuses, payments = [], [], [], []
    for record in records:
        room, starts_at = slot_start(record.slot, as_of)
        price = room_spec(room)[3]
        rate_period = int(starts_at >= rate_change)
        rate_id = catalog.rates[record.tariff][rate_period]
        multiplier = TARIFFS[record.tariff][2 + rate_period]
        room_amount = (Decimal(price) * record.duration * multiplier / 60).quantize(
            MONEY_QUANTUM, rounding=ROUND_HALF_UP
        )
        total = room_amount
        if record.service >= 0:
            service_price = SERVICES[record.service][1]
            services.append((len(bookings), catalog.services[record.service], record.quantity, service_price))
            total += service_price * record.quantity
        created_at = min(starts_at - timedelta(days=record.lead_days), anchor - timedelta(hours=2))
        bookings.append((
            catalog.users[record.user], catalog.rooms[room], rate_id,
            starts_at, starts_at + timedelta(minutes=record.duration), record.guests,
            price, total, created_at,
        ))
        statuses.append(record.final_status)
        payments.append(booking_payments(payment_rng, record.final_status, total, created_at))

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
        INSERT INTO public.booking_services (booking_id, service_id, quantity, unit_price_at_booking)
        VALUES (%s, %s, %s, %s)
        """,
        [(booking_ids[index], service_id, quantity, price)
         for index, service_id, quantity, price in services],
    )
    apply_booking_lifecycle(cursor, booking_ids, statuses, payments)


def existing_counts(cursor, prefix):
    cursor.execute(
        """
        SELECT count(DISTINCT f.id) AS branches, count(b.id) AS bookings
        FROM public.branches AS f
        LEFT JOIN public.rooms AS r ON r.branch_id = f.id
        LEFT JOIN public.bookings AS b ON b.room_id = r.id
        WHERE f.name LIKE %s
        """,
        (prefix + "%",),
    )
    return cursor.fetchone()


def import_file(path, batch_size):
    if batch_size < 1:
        raise ValueError("batch size must be positive")
    with path.open("rb") as raw:
        tag = file_digest(raw, "sha256").hexdigest()[:20]
        raw.seek(0)
        prefix = f"Нагрузка {tag} — "
        with TextIOWrapper(raw, encoding="utf-8") as source:
            count, seed, as_of = read_manifest(source)
            rate_change = datetime.combine(as_of - timedelta(days=90), time.min, MOSCOW)
            with get_admin_connection() as connection, connection.cursor() as cursor:
                database = connection.info.dbname
                cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 2)", (tag,))
                expected = {"branches": BRANCH_COUNT, "bookings": count}
                before = existing_counts(cursor, prefix)
                if before == expected:
                    return database, tag, count, True
                if any(before.values()):
                    raise ValueError(f"dataset {tag} already has an incomplete load: {before}")

                catalog = create_catalog(cursor, tag, prefix, as_of, rate_change)
                payment_rng = Random(seed)
                loaded = 0
                for records in batched(read_bookings(source, count, as_of), batch_size):
                    try:
                        import_batch(cursor, records, catalog, as_of, rate_change, payment_rng)
                    except psycopg.Error as error:
                        raise ValueError(f"database rejected lines {loaded + 2}–{loaded + len(records) + 1}: {error}") from error
                    loaded += len(records)
                    if loaded % (batch_size * 10) == 0:
                        print(f"Prepared {loaded:,} / {count:,} bookings in {database}.", flush=True)
                if existing_counts(cursor, prefix) != expected:
                    raise RuntimeError("loaded records do not match the manifest")
    return database, tag, count, False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="JSONL file produced by data.generate")
    parser.add_argument("--batch-size", type=int, default=1_000)
    args = parser.parse_args()
    try:
        database, tag, count, already_loaded = import_file(args.source, args.batch_size)
    except (OSError, ValueError, RuntimeError, KeyError, psycopg.Error) as error:
        parser.exit(1, f"Import failed: {error}\n")
    status = "Already loaded" if already_loaded else "Committed"
    print(f"{status}: {count:,} bookings in database {database} (dataset {tag}).")


if __name__ == "__main__":
    main()
