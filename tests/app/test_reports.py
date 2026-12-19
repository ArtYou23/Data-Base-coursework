from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.database import get_connection
from app.services import reports as report_service
from conftest import get_test_admin_connection


@pytest.fixture
def report_data(client, monkeypatch):
    token = uuid4().hex
    with get_test_admin_connection() as connection:
        with connection.transaction(force_rollback=True):
            current_month = connection.execute(
                "SELECT (CURRENT_TIMESTAMP AT TIME ZONE 'Europe/Moscow')::date AS today"
            ).fetchone()["today"].replace(day=1)
            report_month = (current_month - timedelta(days=1)).replace(day=1)
            start = datetime.combine(report_month + timedelta(days=3), time(10), timezone.utc)
            end = start + timedelta(hours=6)

            def insert_id(query, params):
                return connection.execute(query, params).fetchone()["id"]

            branch_ids = [
                insert_id(
                    """
                    INSERT INTO branches (name, address, time_zone)
                    VALUES (%s, 'Учебный адрес', 'Europe/Moscow') RETURNING id
                    """,
                    (f"Отчётный филиал {index} {token}",),
                )
                for index in (1, 2)
            ]
            user_id = insert_id(
                """
                INSERT INTO users (full_name, email, password_hash, created_at)
                VALUES ('Тестовый клиент', %s, 'test-only', %s) RETURNING id
                """,
                (f"report-{token}@example.test", start - timedelta(days=10)),
            )
            type_id = insert_id(
                "INSERT INTO room_types (name) VALUES (%s) RETURNING id",
                (f"Тип помещения {token}",),
            )
            tariff_id = insert_id(
                "INSERT INTO tariffs (name, min_duration_minutes) VALUES (%s, 60) RETURNING id",
                (f"Тариф {token}",),
            )
            rate_id = insert_id(
                """
                INSERT INTO tariff_rates (tariff_id, valid_from, price_multiplier)
                VALUES (%s, %s, 1) RETURNING id
                """,
                (tariff_id, start - timedelta(days=10)),
            )

            def create_room(branch_id, name, status="active"):
                return insert_id(
                    """
                    INSERT INTO rooms (branch_id, room_type_id, name, capacity, base_hourly_price, status)
                    VALUES (%s, %s, %s, 10, 100, %s) RETURNING id
                    """,
                    (branch_id, type_id, name, status),
                )

            room_id = create_room(branch_ids[0], "Рабочая")
            empty_room_id = create_room(branch_ids[0], "Свободная")
            inactive_room_id = create_room(branch_ids[0], "Неактивная", "inactive")
            other_room_id = create_room(branch_ids[1], "Другой филиал")

            def booking(room, hour_from, hour_to, final_status):
                starts_at = start + timedelta(hours=hour_from)
                ends_at = start + timedelta(hours=hour_to)
                created_at = starts_at - timedelta(days=1)
                amount = 100 * (hour_to - hour_from)
                booking_id = insert_id(
                    """
                    INSERT INTO bookings (
                        user_id, room_id, tariff_rate_id, starts_at, ends_at, guest_count,
                        status, base_hourly_price_at_booking, total_amount, created_at
                    ) VALUES (%s, %s, %s, %s, %s, 2, 'pending', 100, %s, %s) RETURNING id
                    """,
                    (user_id, room, rate_id, starts_at, ends_at, amount, created_at),
                )
                payment_at = created_at + timedelta(minutes=10)
                charge_status = "failed" if final_status == "pending" else "succeeded"
                connection.execute(
                    """
                    INSERT INTO payments (booking_id, amount, operation_type, status, created_at)
                    VALUES (%s, %s, 'charge', %s, %s)
                    """,
                    (booking_id, amount, charge_status, payment_at),
                )
                if final_status == "pending":
                    return
                connection.execute(
                    "UPDATE bookings SET status = 'confirmed' WHERE id = %s",
                    (booking_id,),
                )
                if final_status == "cancelled":
                    connection.execute(
                        """
                        INSERT INTO payments (booking_id, amount, operation_type, status, created_at)
                        VALUES (%s, %s, 'refund', 'succeeded', %s)
                        """,
                        (booking_id, amount, payment_at + timedelta(minutes=30)),
                    )
                if final_status in ("completed", "cancelled"):
                    connection.execute(
                        "UPDATE bookings SET status = %s WHERE id = %s",
                        (final_status, booking_id),
                    )

            booking(room_id, -1, 1, "confirmed")
            booking(room_id, 1, 3, "completed")
            booking(room_id, 3, 4, "pending")
            booking(room_id, 4, 5, "cancelled")
            booking(room_id, 6, 7, "confirmed")
            booking(other_room_id, 2, 4, "completed")
            connection.execute("REFRESH MATERIALIZED VIEW public.mv_branch_cash_monthly")

            @contextmanager
            def app_connection():
                with connection.transaction():
                    connection.execute("SET LOCAL ROLE coworking_app")
                    yield connection
                    connection.execute("RESET ROLE")

            monkeypatch.setattr(report_service, "get_connection", app_connection)
            yield {
                "branch_id": branch_ids[0],
                "other_branch_id": branch_ids[1],
                "room_id": room_id,
                "empty_room_id": empty_room_id,
                "inactive_room_id": inactive_room_id,
                "other_room_id": other_room_id,
                "start": start,
                "end": end,
                "report_month": report_month,
                "current_month": current_month,
            }


def period_params(data):
    return {
        "date_from": data["start"].isoformat(),
        "date_to": data["end"].isoformat(),
        "branch_id": data["branch_id"],
    }


def month_params(data):
    return {
        "date_from": data["report_month"].isoformat(),
        "date_to": data["current_month"].isoformat(),
        "branch_id": data["branch_id"],
    }

@pytest.mark.usefixtures("catalog_admin_access")
def test_occupancy_clips_intervals_and_keeps_empty_rooms(client, report_data):
    response = client.get("/reports/occupancy", params=period_params(report_data))
    assert response.status_code == 200, response.text
    rows = {row["room_id"]: row for row in response.json()}
    assert set(rows) == {report_data["room_id"], report_data["empty_room_id"]}

    occupied = rows[report_data["room_id"]]
    assert occupied["booking_count"] == 2
    assert Decimal(occupied["period_hours"]) == 6
    assert Decimal(occupied["booked_hours"]) == 3
    assert Decimal(occupied["occupancy_pct"]) == 50

    empty = rows[report_data["empty_room_id"]]
    assert empty["booking_count"] == 0
    assert Decimal(empty["booked_hours"]) == 0
    assert Decimal(empty["occupancy_pct"]) == 0

@pytest.mark.usefixtures("catalog_admin_access")
def test_occupancy_filters_branch_and_supports_default_period(client, report_data):
    params = period_params(report_data)
    params["branch_id"] = report_data["other_branch_id"]
    response = client.get("/reports/occupancy", params=params)
    assert response.status_code == 200, response.text
    assert len(response.json()) == 1
    row = response.json()[0]
    assert row["room_id"] == report_data["other_room_id"]
    assert Decimal(row["booked_hours"]) == 2
    assert Decimal(row["occupancy_pct"]) == Decimal("33.33")

    params.pop("branch_id")
    response = client.get("/reports/occupancy", params=params)
    assert response.status_code == 200, response.text
    assert {report_data["room_id"], report_data["other_room_id"]} <= {
        row["room_id"] for row in response.json()
    }

    response = client.get("/reports/occupancy", params={"branch_id": report_data["branch_id"]})
    assert response.status_code == 200, response.text
    assert all(Decimal(row["period_hours"]) == 168 for row in response.json())

    response = client.get("/reports/occupancy", params={
        "branch_id": report_data["branch_id"], "date_from": report_data["start"].isoformat(),
    })
    assert response.status_code == 200, response.text
    assert all(Decimal(row["period_hours"]) == 168 for row in response.json())

@pytest.mark.usefixtures("catalog_admin_access")
def test_room_bookings_all_time_and_period(client, report_data):
    response = client.get("/reports/room-bookings", params={"branch_id": report_data["branch_id"]})
    assert response.status_code == 200, response.text
    assert {row["room_id"]: row["booking_count"] for row in response.json()} == {
        report_data["room_id"]: 4,
        report_data["empty_room_id"]: 0,
        report_data["inactive_room_id"]: 0,
    }

    response = client.get("/reports/room-bookings", params=period_params(report_data))
    assert response.status_code == 200, response.text
    assert {row["room_id"]: row["booking_count"] for row in response.json()} == {
        report_data["room_id"]: 2,
        report_data["empty_room_id"]: 0,
        report_data["inactive_room_id"]: 0,
    }

@pytest.mark.usefixtures("catalog_admin_access")
def test_monthly_bookings_filters_by_month_and_branch(client, report_data):
    response = client.get("/reports/bookings", params=month_params(report_data))
    assert response.status_code == 200, response.text
    assert len(response.json()) == 1
    row = response.json()[0]
    assert row["branch_id"] == report_data["branch_id"]
    assert row["booking_month"] == report_data["report_month"].isoformat()
    assert row["total_bookings"] == 5
    assert row["confirmed_bookings"] == 2
    assert row["completed_bookings"] == 1
    assert row["pending_bookings"] == 1
    assert row["cancelled_bookings"] == 1
    assert Decimal(row["cancellation_pct"]) == 20

@pytest.mark.usefixtures("catalog_admin_access")
def test_cash_flow_excludes_failed_payments_and_subtracts_refunds(client, report_data):
    response = client.get("/reports/cash-flow", params=month_params(report_data))
    assert response.status_code == 200, response.text
    assert len(response.json()) == 1
    row = response.json()[0]
    assert row["branch_id"] == report_data["branch_id"]
    assert row["payment_month"] == report_data["report_month"].isoformat()
    assert Decimal(row["charges"]) == 600
    assert Decimal(row["refunds"]) == 100
    assert Decimal(row["net_cash"]) == 500
    assert Decimal(row["net_cash_to_date"]) == 500
    assert Decimal(row["change_vs_previous_month"]) == 500

@pytest.mark.usefixtures("catalog_admin_access")
@pytest.mark.parametrize(
    "path, params",
    [
        ("/reports/occupancy", {"branch_id": 0}),
        ("/reports/occupancy", {"date_from": "2026-02-01T10:00:00"}),
        ("/reports/occupancy", {
            "date_from": "2026-02-01T12:00:00Z",
            "date_to": "2026-02-01T12:00:00Z",
        }),
        ("/reports/room-bookings", {
            "date_from": "2026-02-02T10:00:00Z",
            "date_to": "2026-02-01T10:00:00Z",
        }),
        ("/reports/bookings", {"date_from": "2026-02-02"}),
        ("/reports/cash-flow", {"date_from": "2026-03-01", "date_to": "2026-02-01"}),
    ],
)
def test_report_filter_validation(client, path, params):
    assert client.get(path, params=params).status_code == 422

@pytest.mark.usefixtures("catalog_admin_access")
def test_unknown_branch_returns_empty_results(client):
    response = client.get("/reports/occupancy", params={"branch_id": 999999999999})
    assert response.status_code == 200
    assert response.json() == []


def test_report_views_are_readable_by_application_role(client):
    with get_connection() as connection:
        assert connection.execute("SELECT current_user").fetchone()["current_user"] == "coworking_app"
        for view in (
            "public.v_room_booking_counts",
            "public.v_branch_booking_monthly",
            "public.mv_branch_cash_monthly",
        ):
            assert connection.execute(
                "SELECT has_table_privilege(current_user, %s, 'SELECT') AS allowed",
                (view,),
            ).fetchone()["allowed"]


def test_swagger_contains_reports_and_query_filters(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    for route in ("occupancy", "room-bookings", "bookings", "cash-flow"):
        operation = paths[f"/reports/{route}"]["get"]
        assert operation["tags"] == ["Аналитические отчёты"]
        assert {p["name"] for p in operation["parameters"]} == {
            "branch_id", "date_from", "date_to",
        }

REPORT_ENDPOINTS = [
    "/reports/occupancy",
    "/reports/room-bookings",
    "/reports/bookings",
    "/reports/cash-flow",
]


@pytest.mark.parametrize("endpoint", REPORT_ENDPOINTS)
def test_unauthorized_cannot_access_reports(
    client,
    endpoint,
):
    response = client.get(endpoint)

    assert response.status_code == 401, response.text
    assert response.json()["code"] == "UNAUTHORIZED"


@pytest.mark.parametrize("endpoint", REPORT_ENDPOINTS)
def test_client_cannot_access_reports(
    authorized_client,
    endpoint,
):
    response = authorized_client.get(endpoint)

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "FORBIDDEN"


@pytest.mark.parametrize("endpoint", REPORT_ENDPOINTS)
def test_manager_can_access_reports(
    manager_client,
    endpoint,
):
    response = manager_client.get(endpoint)

    assert response.status_code == 200, response.text
    assert isinstance(response.json(), list)


@pytest.mark.parametrize("endpoint", REPORT_ENDPOINTS)
def test_admin_can_access_reports(
    admin_client,
    endpoint,
):
    response = admin_client.get(endpoint)

    assert response.status_code == 200, response.text
    assert isinstance(response.json(), list)