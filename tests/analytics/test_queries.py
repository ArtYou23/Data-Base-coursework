"""Integration tests for the actual SELECT statements in analytics/queries.sql."""

from contextlib import closing
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from itertools import count
from pathlib import Path
import re
from uuid import uuid4

import pytest

from data.database import get_admin_connection


QUERIES_FILE = Path(__file__).resolve().parents[2] / "analytics" / "queries.sql"
MOSCOW = timezone(timedelta(hours=3))


@pytest.fixture(scope="module")
def analytics_queries():
    parts = re.split(r"(?m)^-- (\d+)\. [^\n]+\n", QUERIES_FILE.read_text(encoding="utf-8"))
    return {
        int(number): statement
        for number, statement in zip(parts[1::2], parts[2::2], strict=True)
    }


class Scenario:
    def __init__(self, connection, queries):
        self.connection = connection
        self.queries = queries
        self.today = (
            connection.execute("SELECT CURRENT_TIMESTAMP AS now")
            .fetchone()["now"]
            .astimezone(MOSCOW)
            .date()
        )
        token = uuid4()
        self.ids = count(-1 - token.int % (10**15), -1)
        self.branch = f"Учебный тест {token.hex}"
        self.branch_id = self.insert(
            """
            INSERT INTO public.branches (id, name, address, time_zone)
            OVERRIDING SYSTEM VALUE VALUES (%s, %s, 'Учебный адрес', 'Europe/Moscow')
            """,
            self.branch,
        )
        room_type_id = self.insert(
            "INSERT INTO public.room_types (id, name) OVERRIDING SYSTEM VALUE VALUES (%s, %s)",
            self.branch,
        )
        self.rooms = {
            name: self.insert(
                """
                INSERT INTO public.rooms (id, branch_id, room_type_id, name, capacity, base_hourly_price)
                OVERRIDING SYSTEM VALUE VALUES (%s, %s, %s, %s, 6, 1000)
                """,
                self.branch_id, room_type_id, name,
            )
            for name in ("Рабочая", "Свободная")
        }
        self.user_id = self.insert(
            """
            INSERT INTO public.users (id, full_name, email, password_hash, is_active, created_at)
            OVERRIDING SYSTEM VALUE
            VALUES (%s, 'Клиент автотеста', %s, 'test-only', false, %s)
            """,
            f"{token.hex}@analytics-test.example.test",
            datetime.combine(self.today - timedelta(days=365), time.min, MOSCOW),
        )
        tariff_id = self.insert(
            """
            INSERT INTO public.tariffs (id, name, min_duration_minutes)
            OVERRIDING SYSTEM VALUE VALUES (%s, %s, 60)
            """,
            self.branch,
        )
        self.rate_id = self.insert(
            """
            INSERT INTO public.tariff_rates (id, tariff_id, valid_from, price_multiplier)
            OVERRIDING SYSTEM VALUE VALUES (%s, %s, %s, 1)
            """,
            tariff_id,
            datetime.combine(self.today - timedelta(days=365), time.min, MOSCOW),
        )

    def insert(self, statement, *values):
        row_id = next(self.ids)
        self.connection.execute(statement, (row_id, *values))
        return row_id

    def booking(self, day, hour, status, amount=1000, paid_at=None):
        starts_at = datetime.combine(day, time(hour), MOSCOW)
        booking_id = self.insert(
            """
            INSERT INTO public.bookings (
                id, user_id, room_id, tariff_rate_id, starts_at, ends_at, guest_count,
                status, base_hourly_price_at_booking, total_amount, created_at
            ) OVERRIDING SYSTEM VALUE VALUES (%s, %s, %s, %s, %s, %s, 2, 'pending', %s, %s, %s)
            """,
            self.user_id, self.rooms["Рабочая"], self.rate_id,
            starts_at, starts_at + timedelta(hours=1), amount, amount,
            starts_at - timedelta(days=10),
        )
        if status in ("confirmed", "completed") or (status == "cancelled" and paid_at is not None):
            charge_at = paid_at or starts_at - timedelta(days=1)
            self.payment(booking_id, charge_at, amount)
            self.set_status(booking_id, "confirmed")
            if status == "cancelled":
                self.payment(booking_id, charge_at + timedelta(minutes=30), amount, operation="refund")
        if status in ("completed", "cancelled"):
            self.set_status(booking_id, status)
        return booking_id

    def set_status(self, booking_id, status):
        self.connection.execute(
            "UPDATE public.bookings SET status = %s WHERE id = %s",
            (status, booking_id),
        )

    def payment(self, booking_id, occurred_at, amount, operation="charge", status="succeeded"):
        self.insert(
            """
            INSERT INTO public.payments (id, booking_id, created_at, amount, operation_type, status)
            OVERRIDING SYSTEM VALUE VALUES (%s, %s, %s, %s, %s, %s)
            """,
            booking_id, occurred_at, amount, operation, status,
        )

    def report(self, number):
        # Use the fixture's transaction so the application role can see
        # uncommitted test data. Restore the owner's role before fixture writes.
        with self.connection.transaction():
            self.connection.execute("SET LOCAL ROLE coworking_app")
            role = self.connection.execute("SELECT current_user AS role").fetchone()
            assert role["role"] == "coworking_app"
            rows = self.connection.execute(self.queries[number]).fetchall()
            self.connection.execute("RESET ROLE")
        return [row for row in rows if row["branch"] == self.branch]


@pytest.fixture
def scenario(analytics_queries):
    # The transaction rolls back even when an assertion fails. Explicit negative
    # IDs are reserved for the fixture rows; audit triggers still run normally.
    with closing(get_admin_connection("coworking_test")) as connection:
        with connection.transaction(force_rollback=True):
            yield Scenario(connection, analytics_queries)


def test_room_counts_exclude_cancellations_and_include_empty_rooms(scenario):
    scenario.booking(scenario.today - timedelta(days=2), 9, "completed")
    tomorrow = scenario.today + timedelta(days=1)
    scenario.booking(tomorrow, 9, "confirmed")
    scenario.booking(tomorrow, 11, "pending")
    scenario.booking(tomorrow, 13, "cancelled")

    rows = scenario.report(1)
    assert len(rows) == 2
    counts = {row["room"]: row["booking_count"] for row in rows}
    assert counts == {"Рабочая": 3, "Свободная": 0}


def test_monthly_cash_uses_successful_local_payments_and_fills_empty_months(scenario):
    current_month = scenario.today.replace(day=1)
    last_month = (current_month - timedelta(days=1)).replace(day=1)
    earlier_month = (last_month - timedelta(days=1)).replace(day=1)
    # 00:15 in Moscow falls in the preceding UTC month.
    earlier_payment = datetime.combine(earlier_month, time(0, 15), MOSCOW)
    last_payment = datetime.combine(last_month, time(0, 15), MOSCOW)

    scenario.booking(earlier_month + timedelta(days=2), 10, "completed", paid_at=earlier_payment)
    scenario.booking(earlier_month + timedelta(days=2), 12, "cancelled", 200, paid_at=earlier_payment)
    scenario.booking(last_month + timedelta(days=2), 10, "completed", 700, paid_at=last_payment)
    pending = scenario.booking(last_month + timedelta(days=2), 12, "pending", 9000)
    scenario.payment(pending, last_payment, 9000, status="failed")
    scenario.payment(pending, last_payment + timedelta(minutes=30), 9000, status="pending")

    rows = scenario.report(7)
    assert len(rows) == 6
    cash = {
        row["payment_month"]: (
            row["charges"], row["refunds"], row["net_cash"],
            row["net_cash_to_date"], row["change_vs_previous_month"],
        )
        for row in rows
    }
    assert cash[earlier_month] == (1200, 200, 1000, 1000, 1000)
    assert cash[last_month] == (700, 0, 700, 1700, -300)
    assert cash[current_month] == (0, 0, 0, 1700, -700)
    empty_months = [row for row in rows if row["payment_month"] < earlier_month]
    assert len(empty_months) == 3
    for index, row in enumerate(empty_months):
        expected = (0, 0, 0, 0, None if index == 0 else 0)
        assert cash[row["payment_month"]] == expected


def test_peak_hours_rank_ties_and_include_lower_ranks_in_the_denominator(scenario):
    past_days = [scenario.today - timedelta(days=offset) for offset in range(1, 31)]
    weekdays = [day for day in past_days if day.weekday() < 5]
    weekend = [day for day in past_days if day.weekday() >= 5]
    for hour, visits in ((9, 5), (11, 5), (13, 3), (15, 2), (17, 1)):
        for day in weekdays[:visits]:
            scenario.booking(day, hour, "completed")
    scenario.booking(weekend[0], 10, "completed")
    scenario.booking(weekend[1], 10, "completed")
    scenario.booking(weekend[0], 14, "completed")
    scenario.booking(weekdays[0], 19, "cancelled")
    scenario.booking(weekdays[0], 20, "pending")
    scenario.booking(scenario.today - timedelta(days=31), 9, "completed")
    scenario.booking(scenario.today, 9, "completed")

    rows = scenario.report(8)
    assert len(rows) == 6
    ranked = {
        (row["day_type"], row["start_hour"]): (
            row["completed_bookings"], row["demand_rank"], row["share_of_day_type_pct"],
        )
        for row in rows
    }
    assert ranked == {
        ("weekday", 9): (5, 1, Decimal("31.3")),
        ("weekday", 11): (5, 1, Decimal("31.3")),
        ("weekday", 13): (3, 2, Decimal("18.8")),
        ("weekday", 15): (2, 3, Decimal("12.5")),
        ("weekend", 10): (2, 1, Decimal("66.7")),
        ("weekend", 14): (1, 2, Decimal("33.3")),
    }
