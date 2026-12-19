from datetime import datetime, timedelta
from uuid import uuid4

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


@pytest.fixture
def equipped_rooms(booking_connection, created_room, room_dependencies):
    first_equipment = room_dependencies["equipment_id"]
    second_equipment = booking_connection.execute(
        "INSERT INTO equipment (name, unit) VALUES (%s, 'шт.') RETURNING id",
        (f"Доска {uuid4().hex}",),
    ).fetchone()["id"]
    other_room = booking_connection.execute(
        """
        INSERT INTO rooms (branch_id, room_type_id, name, capacity, base_hourly_price, status)
        VALUES (%s, %s, %s, 10, 1000, 'active') RETURNING id
        """,
        (
            created_room["branch_id"],
            created_room["room_type_id"],
            f"Комната {uuid4().hex}",
        ),
    ).fetchone()["id"]
    with booking_connection.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO room_equipment (room_id, equipment_id, quantity)
            VALUES (%s, %s, 1)
            """,
            [
                (created_room["id"], first_equipment),
                (created_room["id"], second_equipment),
                (other_room, first_equipment),
            ],
        )
    return {
        "complete_room": created_room["id"],
        "partial_room": other_room,
        "equipment_ids": [first_equipment, second_equipment],
    }


def test_available_room_contains_all_required_equipment(
    authorized_client, availability_params, equipped_rooms
):
    response = authorized_client.get(
        "/rooms/available",
        params={**availability_params, "equipment_ids": equipped_rooms["equipment_ids"]},
    )
    assert response.status_code == 200, response.text
    assert {room["id"] for room in response.json()} == {equipped_rooms["complete_room"]}


def test_single_and_duplicate_equipment_ids(
    authorized_client, availability_params, equipped_rooms
):
    first_equipment = equipped_rooms["equipment_ids"][0]
    expected = {equipped_rooms["complete_room"], equipped_rooms["partial_room"]}
    for equipment_ids in ([first_equipment], [first_equipment, first_equipment]):
        response = authorized_client.get(
            "/rooms/available",
            params={**availability_params, "equipment_ids": equipment_ids},
        )
        assert response.status_code == 200, response.text
        assert {room["id"] for room in response.json()} == expected


def test_availability_without_equipment_filter_keeps_existing_results(
    authorized_client, availability_params, equipped_rooms
):
    response = authorized_client.get("/rooms/available", params=availability_params)
    assert response.status_code == 200, response.text
    assert {room["id"] for room in response.json()} == {
        equipped_rooms["complete_room"], equipped_rooms["partial_room"]
    }


def test_unknown_equipment_returns_no_rooms(
    authorized_client, availability_params, equipped_rooms
):
    unknown_id = 999999999999
    response = authorized_client.get(
        "/rooms/available",
        params={**availability_params, "equipment_ids": [*equipped_rooms["equipment_ids"], unknown_id]},
    )
    assert response.status_code == 200, response.text
    assert response.json() == []


def test_matching_equipped_room_with_booking_is_unavailable(
    authorized_client, availability_params, equipped_rooms, created_booking
):
    response = authorized_client.get(
        "/rooms/available",
        params={**availability_params, "equipment_ids": equipped_rooms["equipment_ids"]},
    )
    assert response.status_code == 200, response.text
    assert response.json() == []


def test_matching_equipped_room_under_maintenance_is_unavailable(
    authorized_client, booking_connection, availability_params, equipped_rooms
):
    booking_connection.execute(
        """
        INSERT INTO maintenance_blocks (room_id, starts_at, ends_at, reason)
        VALUES (%s, %s, %s, 'Полная проверка оборудования')
        """,
        (
            equipped_rooms["complete_room"],
            availability_params["starts_at"],
            availability_params["ends_at"],
        ),
    )
    response = authorized_client.get(
        "/rooms/available",
        params={**availability_params, "equipment_ids": equipped_rooms["equipment_ids"]},
    )
    assert response.status_code == 200, response.text
    assert response.json() == []


@pytest.mark.parametrize("equipment_id", [0, -1, "projector"])
def test_invalid_required_equipment_id(
    authorized_client, availability_params, equipment_id
):
    response = authorized_client.get(
        "/rooms/available",
        params={**availability_params, "equipment_ids": [equipment_id]},
    )
    assert response.status_code == 422
