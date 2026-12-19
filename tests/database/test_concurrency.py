"""Демонстрация конкурентного бронирования в двух независимых сеансах PostgreSQL.

Запуск: python -m pytest -s -v tests/database/test_concurrency.py
Используется только coworking_test, настройки подключения берутся из .env.
"""

import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from dotenv import load_dotenv
from psycopg.pq import TransactionStatus


TEST_DB = "coworking_test"
ROOT = Path(__file__).resolve().parents[2]
LOAD_TIMEOUT = 5
WAIT_FOR_LOCK = 8
STATEMENT_TIMEOUT = "30s"


def connect(*, admin=False):
    """Не используем POSTGRES_DB: даже при .env для API работаем только с тестовой БД."""
    load_dotenv(ROOT / ".env")
    user = os.environ.get("POSTGRES_USER", "postgres") if admin else os.environ.get(
        "APP_DB_USER", "coworking_app"
    )
    if not admin and user != "coworking_app":
        raise ValueError("Для демонстрации APP_DB_USER должен быть coworking_app")
    password_key = "POSTGRES_PASSWORD" if admin else "APP_DB_PASSWORD"
    if password_key not in os.environ:
        raise RuntimeError(f"Не задана переменная {password_key}; заполните .env")
    return psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=os.environ.get("POSTGRES_PORT", "5433"),
        dbname=TEST_DB,
        user=user,
        password=os.environ[password_key],
        connect_timeout=LOAD_TIMEOUT,
        application_name="db_docs_concurrency_admin" if admin else "db_docs_concurrency_app",
        options="-c statement_timeout=30000",
    )


@pytest.fixture
def scenario():
    """Создаём отдельную комнату, тариф и двух клиентов; фиксация обязательна для видимости в A и B."""
    tag = f"concurrency-{uuid4().hex}"
    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(days=1)
    with connect(admin=True) as conn:
        assert conn.info.dbname == TEST_DB
        user_a, user_b = [
            conn.execute(
                """INSERT INTO users (full_name, email, password_hash)
                   VALUES (%s, %s, 'test-only') RETURNING id""",
                (f"Concurrency {label}", f"{tag}-{label}@example.invalid"),
            ).fetchone()[0]
            for label in ("a", "b")
        ]
        branch_id = conn.execute(
            "INSERT INTO branches (name, address) VALUES (%s, %s) RETURNING id",
            (tag, "Test address"),
        ).fetchone()[0]
        type_id = conn.execute(
            "INSERT INTO room_types (name) VALUES (%s) RETURNING id", (tag,)
        ).fetchone()[0]
        room_id = conn.execute(
            """INSERT INTO rooms (branch_id, room_type_id, name, capacity, base_hourly_price)
               VALUES (%s, %s, %s, 4, 1000) RETURNING id""",
            (branch_id, type_id, tag),
        ).fetchone()[0]
        tariff_id = conn.execute(
            "INSERT INTO tariffs (name, min_duration_minutes) VALUES (%s, 60) RETURNING id",
            (tag,),
        ).fetchone()[0]
        rate_id = conn.execute(
            """INSERT INTO tariff_rates (tariff_id, valid_from, price_multiplier)
               VALUES (%s, CURRENT_TIMESTAMP - INTERVAL '1 day', 1.0) RETURNING id""",
            (tariff_id,),
        ).fetchone()[0]
    # Выход из контекста: подготовительные записи зафиксированы и видны обоим сеансам.
    data = {
        "user_a": user_a,
        "user_b": user_b,
        "room_id": room_id,
        "tariff_id": tariff_id,
        "start": start,
    }
    try:
        yield data
    finally:
        # Только собственные строки; не TRUNCATE и не сброс последовательностей.
        # Удаление брони само создаёт запись аудита, поэтому журнал чистим после неё.
        with connect(admin=True) as conn:
            booking_ids = [r[0] for r in conn.execute(
                "SELECT id FROM bookings WHERE room_id = %s", (room_id,)
            ).fetchall()]
            conn.execute("DELETE FROM bookings WHERE room_id = %s", (room_id,))
            if booking_ids:
                conn.execute(
                    "DELETE FROM audit_log WHERE table_name = 'bookings' AND record_id = ANY(%s)",
                    (booking_ids,),
                )
            conn.execute("DELETE FROM tariff_rates WHERE id = %s", (rate_id,))
            conn.execute("DELETE FROM tariffs WHERE id = %s", (tariff_id,))
            conn.execute("DELETE FROM rooms WHERE id = %s", (room_id,))
            conn.execute("DELETE FROM room_types WHERE id = %s", (type_id,))
            conn.execute("DELETE FROM branches WHERE id = %s", (branch_id,))
            conn.execute("DELETE FROM users WHERE id IN (%s, %s)", (user_a, user_b))
        print("Cleanup: temporary test records removed.", flush=True)


def begin_read_committed(conn):
    conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
    conn.execute(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT}'")


def create_booking(conn, *, user_id, room_id, tariff_id, start, end):
    return conn.execute(
        "SELECT public.create_booking(%s, %s, %s, %s, %s, %s)",
        (user_id, room_id, tariff_id, start, end, 2),
    ).fetchone()[0]


def second_transaction(conn, data):
    """Выполняется в другом потоке и на другом PostgreSQL-подключении."""
    try:
        begin_read_committed(conn)
        print("B: attempting an overlapping booking; waiting for A's lock...", flush=True)
        try:
            create_booking(
                conn,
                user_id=data["user_b"],
                room_id=data["room_id"],
                tariff_id=data["tariff_id"],
                start=data["start"] + timedelta(hours=1),
                end=data["start"] + timedelta(hours=3),
            )
        except psycopg.errors.ExclusionViolation as exc:
            assert exc.sqlstate == "23P01"
            assert exc.diag.constraint_name == "bookings_no_overlap"
            assert conn.info.transaction_status == TransactionStatus.INERROR
            print(f"B: PostgreSQL error {exc.sqlstate}, constraint {exc.diag.constraint_name}", flush=True)
            conn.rollback()
            assert conn.info.transaction_status == TransactionStatus.IDLE
            print("B: ROLLBACK; transaction is idle.", flush=True)
            return exc.sqlstate, exc.diag.constraint_name
        # Если ограничение не сработало, тест должен упасть, а запись B не фиксируем.
        raise AssertionError("Overlapping booking was incorrectly accepted")
    finally:
        if conn.info.transaction_status != TransactionStatus.IDLE:
            conn.rollback()


def test_concurrent_overlapping_bookings(scenario):
    data = scenario
    start = data["start"]
    end = start + timedelta(hours=2)

    # Два независимых подключения к одной БД от имени прикладной роли.
    with connect() as a, connect() as b:
        pid_a, pid_b = a.info.backend_pid, b.info.backend_pid
        assert a.info.dbname == b.info.dbname == TEST_DB
        assert pid_a != pid_b
        print(f"Sessions: A pid={pid_a}, B pid={pid_b}; room_id={data['room_id']}", flush=True)
        print(f"A: [{start.isoformat()}, {end.isoformat()})", flush=True)
        print(f"B: [{(start + timedelta(hours=1)).isoformat()}, {(end + timedelta(hours=1)).isoformat()})", flush=True)

        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                begin_read_committed(a)
                booking_a = create_booking(
                    a,
                    user_id=data["user_a"],
                    room_id=data["room_id"],
                    tariff_id=data["tariff_id"],
                    start=start,
                    end=end,
                )
                print(f"A: booking id={booking_a} inserted; no COMMIT yet.", flush=True)
                future = pool.submit(second_transaction, b, data)

                # Не имитируем ожидание фиксированной задержкой: сервер должен сам
                # подтвердить, что PID B действительно ждёт освобождения блокировки A.
                deadline = time.monotonic() + WAIT_FOR_LOCK
                blockers = []
                while time.monotonic() < deadline:
                    if future.done():
                        future.result()  # показать исходную ошибку, если она произошла
                        pytest.fail("B finished before the lock was observed")
                    blockers = a.execute("SELECT pg_blocking_pids(%s)", (pid_b,)).fetchone()[0]
                    if pid_a in blockers:
                        break
                    time.sleep(0.1)
                assert pid_a in blockers, f"PostgreSQL did not confirm the lock: {blockers}"
                assert not future.done()
                print(f"LOCK CONFIRMED: pg_blocking_pids({pid_b}) = {blockers}", flush=True)

                a.commit()
                assert a.info.transaction_status == TransactionStatus.IDLE
                print(f"A: COMMIT; booking id={booking_a} persisted.", flush=True)

                sqlstate, constraint = future.result(timeout=35)
                assert (sqlstate, constraint) == ("23P01", "bookings_no_overlap")
            finally:
                # При любом сбое освобождаем блокировку до ожидания завершения потока.
                # B имеет statement_timeout; незавершённых транзакций не оставляем.
                a.rollback()

    # Проверяем результат новым независимым подключением после завершения A и B.
    with connect(admin=True) as conn:
        actual = conn.execute(
            """SELECT id, user_id, starts_at, ends_at, status, total_amount
               FROM bookings WHERE room_id = %s ORDER BY id""",
            (data["room_id"],),
        ).fetchall()
        assert actual == [(booking_a, data["user_a"], start, end, "pending", Decimal("2000.00"))], actual
        audit_count = conn.execute(
            """SELECT count(*) FROM audit_log
               WHERE table_name = 'bookings' AND record_id = %s AND operation = 'INSERT'""",
            (booking_a,),
        ).fetchone()[0]
        assert audit_count == 1
    print(f"RESULT: exactly one booking remains (id={booking_a}); amount=2000.00; audit INSERT=1.", flush=True)
