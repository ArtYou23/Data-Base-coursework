from datetime import datetime, timedelta

import pytest


@pytest.fixture
def availability_params(booking_data, created_room):
    return {
        "starts_at": booking_data["starts_at"],
        "ends_at": booking_data["ends_at"],
        "guest_count": 4,
        "branch_id": created_room["branch_id"],
    }


def test_available_room(
    authorized_client,
    created_room,
    availability_params,
):
    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 200, response.text

    rooms = response.json()

    assert any(room["id"] == created_room["id"] for room in rooms)


def test_booked_room_unavailable(
    authorized_client,
    created_booking,
    availability_params,
):
    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 200

    rooms = response.json()

    assert all(
        room["id"] != created_booking["room_id"]
        for room in rooms
    )


def test_adjacent_booking_available(
    authorized_client,
    created_booking,
    availability_params,
):
    starts_at = datetime.fromisoformat(created_booking["ends_at"])

    availability_params["starts_at"] = starts_at.isoformat()
    availability_params["ends_at"] = (
        starts_at + timedelta(hours=2)
    ).isoformat()

    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 200

    assert any(
        room["id"] == created_booking["room_id"]
        for room in response.json()
    )


def test_partial_overlap(
    authorized_client,
    created_booking,
    availability_params,
):
    starts_at = datetime.fromisoformat(
        created_booking["starts_at"]
    )

    availability_params["starts_at"] = (
        starts_at - timedelta(hours=1)
    ).isoformat()

    availability_params["ends_at"] = (
        starts_at + timedelta(hours=1)
    ).isoformat()

    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 200

    assert all(
        room["id"] != created_booking["room_id"]
        for room in response.json()
    )


def test_room_available_after_cancellation(
    authorized_client,
    created_booking,
    availability_params,
):
    booking_id = created_booking["id"]

    cancellation = authorized_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert cancellation.status_code == 200

    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 200

    assert any(
        room["id"] == created_booking["room_id"]
        for room in response.json()
    )


def test_room_under_maintenance(
    authorized_client,
    booking_connection,
    created_room,
    availability_params,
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
            created_room["id"],
            availability_params["starts_at"],
            availability_params["ends_at"],
            "Техническое обслуживание",
        ),
    )

    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 200

    assert all(
        room["id"] != created_room["id"]
        for room in response.json()
    )


def test_inactive_room_unavailable(
    authorized_client,
    booking_connection,
    created_room,
    availability_params,
):
    booking_connection.execute(
        """
        UPDATE rooms
        SET status = 'inactive'
        WHERE id = %s
        """,
        (created_room["id"],),
    )

    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 200

    assert all(
        room["id"] != created_room["id"]
        for room in response.json()
    )


def test_insufficient_capacity(
    authorized_client,
    created_room,
    availability_params,
):
    availability_params["guest_count"] = 100

    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 200

    assert all(
        room["id"] != created_room["id"]
        for room in response.json()
    )


def test_price_filter(
    authorized_client,
    created_room,
    availability_params,
):
    availability_params["price_max"] = "500.00"

    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 200

    assert all(
        room["id"] != created_room["id"]
        for room in response.json()
    )


def test_invalid_availability_period(
    authorized_client,
    availability_params,
):
    availability_params["ends_at"] = availability_params["starts_at"]

    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 422


def test_invalid_guest_count(
    authorized_client,
    availability_params,
):
    availability_params["guest_count"] = 0

    response = authorized_client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 422


def test_unauthorized_availability(
    client,
    availability_params,
):
    response = client.get(
        "/rooms/available",
        params=availability_params,
    )

    assert response.status_code == 401