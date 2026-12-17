"""Generate independent load-test input as JSON Lines.

Run from the repo root: python -m data.generate path/to/load.jsonl
"""

import argparse
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
from random import Random
from typing import NamedTuple


FORMAT_VERSION = 1
DEFAULT_BOOKINGS = 100_000
DEFAULT_SEED = 2026
MOSCOW = timezone(timedelta(hours=3))
BRANCH_COUNT = 16
ROOMS_PER_BRANCH = 12
ROOM_COUNT = BRANCH_COUNT * ROOMS_PER_BRANCH
USER_COUNT = 2_000
ROOM_TYPES = ("Переговорная", "Командная", "Конференц-зал")
ROOM_SPECS = (
    ("Тихая", 0, 4, 800),
    ("Малая", 0, 6, 950),
    ("Командная", 1, 10, 1400),
    ("Конференц-зал", 2, 18, 2200),
)
TARIFFS = (
    ("Стандарт", 60, Decimal("1.00"), Decimal("1.10")),
    ("Для резидентов", 60, Decimal("0.85"), Decimal("0.90")),
    ("Длительная встреча", 120, Decimal("0.92"), Decimal("0.95")),
)
SERVICES = (("Кофе-сет", 450), ("Запись встречи", 650), ("Печать", 80), ("Вода", 100))
HOURS = (9, 11, 13, 15, 17)
DURATIONS = (60, 90, 120)
HISTORY_DAYS = 365
FUTURE_DAYS = 90
SLOTS_PER_DAY = ROOM_COUNT * len(HOURS)
TOTAL_SLOTS = (HISTORY_DAYS + FUTURE_DAYS) * SLOTS_PER_DAY


class BookingRecord(NamedTuple):
    slot: int
    user: int
    tariff: int
    duration: int
    guests: int
    service: int
    quantity: int
    lead_days: int
    final_status: str


def slot_start(slot, as_of):
    day, room_slot = divmod(slot, SLOTS_PER_DAY)
    room, hour_index = divmod(room_slot, len(HOURS))
    starts_at = datetime.combine(
        as_of + timedelta(days=day - HISTORY_DAYS),
        time(HOURS[hour_index]),
        MOSCOW,
    )
    return room, starts_at


def room_spec(room):
    return ROOM_SPECS[(room % ROOMS_PER_BRANCH) % len(ROOM_SPECS)]


def generate_records(booking_count, seed, as_of):
    rng = Random(seed)
    for slot in rng.sample(range(TOTAL_SLOTS), booking_count):
        room, starts_at = slot_start(slot, as_of)
        tariff = rng.randrange(len(TARIFFS))
        _, minimum, _, _ = TARIFFS[tariff]
        past = starts_at.date() < as_of
        if past:
            status = rng.choices(("completed", "cancelled"), (9, 1))[0]
        else:
            status = rng.choices(("confirmed", "pending", "cancelled"), (6, 3, 1))[0]
        service = rng.randrange(len(SERVICES)) if rng.random() < 0.48 else -1
        yield BookingRecord(
            slot=slot,
            user=rng.randrange(USER_COUNT),
            tariff=tariff,
            duration=rng.choice([minutes for minutes in DURATIONS if minutes >= minimum]),
            guests=rng.randint(1, room_spec(room)[2]),
            service=service,
            quantity=rng.randint(1, 3) if service >= 0 else 0,
            lead_days=rng.randint(1, 21),
            final_status=status,
        )


def generate_file(path, booking_count, seed, as_of):
    if not 1 <= booking_count <= TOTAL_SLOTS:
        raise ValueError(f"booking count must be between 1 and {TOTAL_SLOTS:,}")
    # Validate the full calendar before opening the output file.
    as_of - timedelta(days=HISTORY_DAYS + 30)
    as_of + timedelta(days=FUTURE_DAYS)
    header = {
        "version": FORMAT_VERSION,
        "booking_count": booking_count,
        "seed": seed,
        "as_of": as_of.isoformat(),
    }
    with path.open("x", encoding="utf-8", newline="\n") as output:
        output.write(json.dumps(header) + "\n")
        for booking in generate_records(booking_count, seed, as_of):
            output.write(json.dumps(booking._asdict(), separators=(",", ":")) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new JSONL file")
    parser.add_argument("--bookings", type=int, default=DEFAULT_BOOKINGS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(MOSCOW).date())
    args = parser.parse_args()
    try:
        generate_file(args.output, args.bookings, args.seed, args.as_of)
    except (OSError, ValueError, OverflowError) as error:
        parser.exit(1, f"Generation failed: {error}\n")
    print(f"Generated {args.bookings:,} bookings in {args.output}.", flush=True)


if __name__ == "__main__":
    main()
