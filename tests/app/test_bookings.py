from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.database import get_connection
from app.main import app
from app.routers.bookings import get_current_user_id
from app.services import bookings as booking_service

@pytest.fixture
def booking_connection(client, monkeypatch, created_room):
    with get_connection() as connection:
        with connection.transaction(force_rollback=True):

            @contextmanager
            def test_connection():
                with connection.transaction():
                    yield connection

            monkeypatch.setattr(
                booking_service,
                "get_connection",
                test_connection,
            )

            yield connection

@pytest.fixture
def booking_dependencies(
    booking_connection,
    created_room,
):
    connection = booking_connection
    unique_id = uuid4().hex

    user = connection.execute(
        """
        INSERT INTO users (
            full_name,
            email,
            password_hash
        )
        VALUES (%s, %s, %s)
        RETURNING id
        """,
        (
            "Тестовый пользователь",
            f"{unique_id}@example.com",
            "test_password_hash",
        ),
    ).fetchone()

    room = connection.execute(
        """
        UPDATE rooms
        SET
            status = 'active',
            capacity = 10,
            base_hourly_price = 1000
        WHERE id = %s
        RETURNING id
        """,
        (created_room["id"],),
    ).fetchone()

    tariff = connection.execute(
        """
        INSERT INTO tariffs (
            name,
            min_duration_minutes,
            is_active
        )
        VALUES (%s, %s, %s)
        RETURNING id
        """,
        (
            f"Тестовый тариф {unique_id}",
            60,
            True,
        ),
    ).fetchone()

    rate = connection.execute(
        """
        INSERT INTO tariff_rates (
            tariff_id,
            valid_from,
            price_multiplier
        )
        VALUES (%s, %s, %s)
        RETURNING id
        """,
        (
            tariff["id"],
            datetime.now(timezone.utc) - timedelta(days=1),
            Decimal("1.250"),
        ),
    ).fetchone()

    service = connection.execute(
        """
        INSERT INTO services (
            name,
            base_price,
            is_active
        )
        VALUES (%s, %s, %s)
        RETURNING id
        """,
        (
            f"Тестовая услуга {unique_id}",
            Decimal("500.00"),
            True,
        ),
    ).fetchone()

    return {
        "user_id": user["id"],
        "room_id": room["id"],
        "tariff_id": tariff["id"],
        "tariff_rate_id": rate["id"],
        "service_id": service["id"],
    }


@pytest.fixture
def authorized_client(client, booking_dependencies):
    user_id = booking_dependencies["user_id"]

    app.dependency_overrides[get_current_user_id] = lambda: user_id

    try:
        yield client
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)


@pytest.fixture
def booking_data(booking_dependencies):
    starts_at = (
        datetime.now(timezone.utc) + timedelta(days=7)
    ).replace(
        hour=10,
        minute=0,
        second=0,
        microsecond=0,
    )

    ends_at = starts_at + timedelta(hours=2)

    return {
        "room_id": booking_dependencies["room_id"],
        "tariff_id": booking_dependencies["tariff_id"],
        "starts_at": starts_at.isoformat(),
        "ends_at": ends_at.isoformat(),
        "guest_count": 4,
        "services": [
            {
                "service_id": booking_dependencies["service_id"],
                "quantity": 2,
            }
        ],
    }


@pytest.fixture
def created_booking(authorized_client, booking_data):
    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 201, response.text

    return response.json()


def test_create_booking(
    authorized_client,
    booking_data,
    booking_dependencies,
):
    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 201, response.text

    booking = response.json()

    assert booking["user_id"] == booking_dependencies["user_id"]
    assert booking["room_id"] == booking_data["room_id"]
    assert booking["guest_count"] == 4
    assert booking["status"] == "pending"

    assert (
        booking["tariff_rate_id"]
        == booking_dependencies["tariff_rate_id"]
    )

    assert Decimal(booking["total_amount"]) == Decimal("3500.00")


def test_create_booking_without_services(
    authorized_client,
    booking_data,
):
    booking_data["services"] = []

    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 201, response.text

    booking = response.json()

    assert Decimal(booking["total_amount"]) == Decimal("2500.00")


def test_get_booking_by_id(
    authorized_client,
    created_booking,
):
    response = authorized_client.get(
        f"/bookings/{created_booking['id']}"
    )

    assert response.status_code == 200
    assert response.json() == created_booking


def test_get_bookings(
    authorized_client,
    created_booking,
):
    response = authorized_client.get("/bookings")

    assert response.status_code == 200

    bookings = response.json()

    assert any(
        booking["id"] == created_booking["id"]
        for booking in bookings
    )


def test_get_booking_services(
    authorized_client,
    created_booking,
    booking_dependencies,
):
    response = authorized_client.get(
        f"/bookings/{created_booking['id']}/services"
    )

    assert response.status_code == 200

    services = response.json()

    assert len(services) == 1
    assert services[0]["service_id"] == booking_dependencies["service_id"]
    assert services[0]["quantity"] == 2

    assert (
        Decimal(services[0]["unit_price_at_booking"])
        == Decimal("500.00")
    )


def test_filter_bookings(
    authorized_client,
    created_booking,
):
    response = authorized_client.get(
        "/bookings",
        params={
            "room_id": created_booking["room_id"],
            "status": "pending",
        },
    )

    assert response.status_code == 200

    bookings = response.json()

    assert len(bookings) == 1
    assert bookings[0]["id"] == created_booking["id"]


def test_booking_pagination(
    authorized_client,
    created_booking,
):
    response = authorized_client.get(
        "/bookings",
        params={
            "limit": 1,
            "offset": 1,
        },
    )

    assert response.status_code == 200
    assert response.json() == []


def test_booking_not_found(authorized_client):
    response = authorized_client.get(
        "/bookings/9223372036854775807"
    )

    assert response.status_code == 404


def test_overlapping_booking(
    authorized_client,
    created_booking,
    booking_data,
):
    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "BOOKING_CONFLICT"


def test_invalid_booking_period(
    authorized_client,
    booking_data,
):
    booking_data["ends_at"] = booking_data["starts_at"]

    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 422


def test_booking_capacity_exceeded(
    authorized_client,
    booking_data,
):
    booking_data["guest_count"] = 100

    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_GUEST_COUNT"


def test_duplicate_booking_services(
    authorized_client,
    booking_data,
):
    booking_data["services"].append(
        booking_data["services"][0].copy()
    )

    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 422


def test_invalid_service_quantity(
    authorized_client,
    booking_data,
):
    booking_data["services"][0]["quantity"] = 0

    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 422


def test_booking_too_short(
    authorized_client,
    booking_data,
):
    starts_at = datetime.fromisoformat(booking_data["starts_at"])

    booking_data["ends_at"] = (
        starts_at + timedelta(minutes=30)
    ).isoformat()

    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_BOOKING_DURATION"


def test_unavailable_service(
    authorized_client,
    booking_data,
):
    booking_data["services"][0]["service_id"] = 9223372036854775807

    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"


def test_unauthorized_booking(client):
    response = client.get("/bookings")

    assert response.status_code == 401


def test_access_to_another_users_booking(
    authorized_client,
    created_booking,
):
    app.dependency_overrides[get_current_user_id] = (
        lambda: created_booking["user_id"] + 1
    )

    response = authorized_client.get(
        f"/bookings/{created_booking['id']}"
    )

    assert response.status_code == 403