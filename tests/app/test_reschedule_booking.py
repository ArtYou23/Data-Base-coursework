from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.dependencies import get_current_user_id
from app.main import app


@pytest.fixture
def reschedule_data(booking_data):
    starts_at = (
        datetime.fromisoformat(booking_data["starts_at"])
        + timedelta(days=1)
    )

    ends_at = starts_at + timedelta(hours=3)

    return {
        "starts_at": starts_at.isoformat(),
        "ends_at": ends_at.isoformat(),
    }


def test_reschedule_booking(
    authorized_client,
    created_booking,
    reschedule_data,
):
    booking_id = created_booking["id"]

    response = authorized_client.patch(
        f"/bookings/{booking_id}",
        json=reschedule_data,
    )

    assert response.status_code == 200, response.text

    booking = response.json()

    assert booking["id"] == booking_id
    assert booking["status"] == "pending"

    assert datetime.fromisoformat(
        booking["starts_at"]
    ) == datetime.fromisoformat(
        reschedule_data["starts_at"]
    )

    assert datetime.fromisoformat(
        booking["ends_at"]
    ) == datetime.fromisoformat(
        reschedule_data["ends_at"]
    )

    assert Decimal(booking["total_amount"]) == Decimal("4750.00")


def test_reschedule_only_end_time(
    authorized_client,
    created_booking,
):
    starts_at = datetime.fromisoformat(
        created_booking["starts_at"]
    )

    ends_at = starts_at + timedelta(hours=4)

    response = authorized_client.patch(
        f"/bookings/{created_booking['id']}",
        json={"ends_at": ends_at.isoformat()},
    )

    assert response.status_code == 200, response.text

    booking = response.json()

    assert datetime.fromisoformat(
        booking["starts_at"]
    ) == starts_at

    assert Decimal(booking["total_amount"]) == Decimal("6000.00")


def test_reschedule_only_start_time(
    authorized_client,
    created_booking,
):
    starts_at = datetime.fromisoformat(
        created_booking["starts_at"]
    )

    new_start = starts_at + timedelta(hours=1)

    response = authorized_client.patch(
        f"/bookings/{created_booking['id']}",
        json={"starts_at": new_start.isoformat()},
    )

    assert response.status_code == 200, response.text

    assert Decimal(response.json()["total_amount"]) == Decimal(
        "2250.00"
    )


def test_reschedule_empty_request(
    authorized_client,
    created_booking,
):
    response = authorized_client.patch(
        f"/bookings/{created_booking['id']}",
        json={},
    )

    assert response.status_code == 422


def test_reschedule_invalid_period(
    authorized_client,
    created_booking,
):
    response = authorized_client.patch(
        f"/bookings/{created_booking['id']}",
        json={
            "starts_at": created_booking["ends_at"],
            "ends_at": created_booking["starts_at"],
        },
    )

    assert response.status_code == 422


def test_reschedule_invalid_partial_period(
    authorized_client,
    created_booking,
):
    response = authorized_client.patch(
        f"/bookings/{created_booking['id']}",
        json={"ends_at": created_booking["starts_at"]},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_BOOKING_PERIOD"


def test_reschedule_too_short(
    authorized_client,
    created_booking,
):
    starts_at = datetime.fromisoformat(
        created_booking["starts_at"]
    )

    response = authorized_client.patch(
        f"/bookings/{created_booking['id']}",
        json={
            "ends_at": (
                starts_at + timedelta(minutes=30)
            ).isoformat(),
        },
    )

    assert response.status_code == 422

    assert (
        response.json()["code"]
        == "INVALID_BOOKING_DURATION"
    )


def test_reschedule_booking_not_found(
    authorized_client,
    reschedule_data,
):
    response = authorized_client.patch(
        "/bookings/9223372036854775807",
        json=reschedule_data,
    )

    assert response.status_code == 404


def test_reschedule_paid_booking(
    created_booking,
    admin_client,
    reschedule_data,
):
    booking_id = created_booking["id"]

    payment = admin_client.post(
        "/payments",
        json={"booking_id": booking_id},
    )

    assert payment.status_code == 201, payment.text

    response = admin_client.patch(
        f"/bookings/{booking_id}",
        json=reschedule_data,
    )

    assert response.status_code == 409

    assert (
        response.json()["code"]
        == "BOOKING_RESCHEDULE_CONFLICT"
    )


def test_reschedule_cancelled_booking(
    authorized_client,
    created_booking,
    reschedule_data,
):
    booking_id = created_booking["id"]

    cancellation = authorized_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert cancellation.status_code == 200

    response = authorized_client.patch(
        f"/bookings/{booking_id}",
        json=reschedule_data,
    )

    assert response.status_code == 409

    assert (
        response.json()["code"]
        == "BOOKING_RESCHEDULE_CONFLICT"
    )


def test_admin_can_reschedule_booking(
    created_booking,
    admin_client,
    reschedule_data,
):
    response = admin_client.patch(
        f"/bookings/{created_booking['id']}",
        json=reschedule_data,
    )

    assert response.status_code == 200, response.text


def test_manager_cannot_reschedule_booking(
    created_booking,
    manager_client,
    reschedule_data,
):
    response = manager_client.patch(
        f"/bookings/{created_booking['id']}",
        json=reschedule_data,
    )

    assert response.status_code == 403


def test_unauthorized_reschedule(
    client,
    reschedule_data,
):
    response = client.patch(
        "/bookings/1",
        json=reschedule_data,
    )

    assert response.status_code == 401


def test_reschedule_another_users_booking(
    authorized_client,
    created_booking,
    booking_connection,
    reschedule_data,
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
            "Другой клиент",
            f"other-{uuid4().hex}@example.com",
            "test_password_hash",
            "client",
        ),
    ).fetchone()

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user_id,
        lambda: other_user["id"],
    )

    response = authorized_client.patch(
        f"/bookings/{created_booking['id']}",
        json=reschedule_data,
    )

    assert response.status_code == 403


def test_reschedule_maintenance_conflict(
    authorized_client,
    created_booking,
    booking_connection,
    reschedule_data,
):
    booking_connection.execute(
        """
        INSERT INTO maintenance_blocks (
            room_id,
            starts_at,
            ends_at,
            reason
        )
        VALUES (%s, %s, %s, %s)
        """,
        (
            created_booking["room_id"],
            reschedule_data["starts_at"],
            reschedule_data["ends_at"],
            "Техническое обслуживание",
        ),
    )

    response = authorized_client.patch(
        f"/bookings/{created_booking['id']}",
        json=reschedule_data,
    )

    assert response.status_code == 409

    assert (
        response.json()["code"]
        == "ROOM_UNDER_MAINTENANCE"
    )

def test_reschedule_booking_m10(
    authorized_client,
    created_booking,
    booking_data,
    reschedule_data,
):
    """М10. Перенос бронирования на занятый и свободный интервал."""

    booking_id = created_booking["id"]

    original_amount = Decimal(
        created_booking["total_amount"]
    )

    # Создаём вторую бронь на другой период
    second_booking = authorized_client.post(
        "/bookings",
        json={
            **booking_data,
            **reschedule_data,
        },
    )

    assert second_booking.status_code == 201, second_booking.text

    # Пытаемся перенести первую бронь на занятое время
    response = authorized_client.patch(
        f"/bookings/{booking_id}",
        json=reschedule_data,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "BOOKING_CONFLICT"

    # Убеждаемся, что первая бронь не изменилась
    response = authorized_client.get(
        f"/bookings/{booking_id}"
    )

    assert response.status_code == 200

    unchanged_booking = response.json()

    assert (
        unchanged_booking["starts_at"]
        == created_booking["starts_at"]
    )

    assert (
        unchanged_booking["ends_at"]
        == created_booking["ends_at"]
    )

    assert (
        Decimal(unchanged_booking["total_amount"])
        == original_amount
    )

    # Выбираем свободный интервал
    new_start = (
        datetime.fromisoformat(reschedule_data["starts_at"])
        + timedelta(days=1)
    )

    new_end = new_start + timedelta(hours=3)

    # Переносим бронирование
    response = authorized_client.patch(
        f"/bookings/{booking_id}",
        json={
            "starts_at": new_start.isoformat(),
            "ends_at": new_end.isoformat(),
        },
    )

    assert response.status_code == 200, response.text

    updated_booking = response.json()

    assert (
        datetime.fromisoformat(updated_booking["starts_at"])
        == new_start
    )

    assert (
        datetime.fromisoformat(updated_booking["ends_at"])
        == new_end
    )

    # Проверяем пересчёт стоимости
    assert (
        Decimal(updated_booking["total_amount"])
        == Decimal("4750.00")
    )

    # Проверяем сохранение первоначальной тарифной ставки
    assert (
        updated_booking["tariff_rate_id"]
        == created_booking["tariff_rate_id"]
    )

    # Проверяем сохранение дополнительных услуг
    response = authorized_client.get(
        f"/bookings/{booking_id}/services"
    )

    assert response.status_code == 200

    services = response.json()

    assert len(services) == 1
    assert services[0]["quantity"] == 2

    assert (
        Decimal(services[0]["unit_price_at_booking"])
        == Decimal("500.00")
    )