from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.main import app
from app.dependencies import get_current_user_id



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
    booking_connection,
    monkeypatch,
):
    other_user = booking_connection.execute(
        """
        INSERT INTO users (
            full_name,
            email,
            password_hash,
            role
        )
        VALUES (%s, %s, %s, %s)
        RETURNING id
        """,
        (
            "Другой тестовый клиент",
            f"other-booking-{created_booking['id']}@example.com",
            "test_password_hash",
            "client",
        ),
    ).fetchone()

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user_id,
        lambda: other_user["id"],
    )

    response = authorized_client.get(
        f"/bookings/{created_booking['id']}"
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"