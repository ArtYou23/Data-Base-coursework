from datetime import datetime, timedelta, timezone

import pytest

from app.database import get_connection


@pytest.fixture
def block_data(created_room):
    start = datetime.now(timezone.utc) + timedelta(days=10)
    end = start + timedelta(hours=4)

    return {
        "room_id": created_room["id"],
        "starts_at": start.isoformat(),
        "ends_at": end.isoformat(),
        "reason": "Тестовое обслуживание",
    }


@pytest.fixture
def maintenance_data(block_data):
    yield block_data

    with get_connection() as conn:
        if conn.info.dbname != "coworking_test":
            raise RuntimeError("Ожидалось подключение к тестовой БД")

        conn.execute(
            "DELETE FROM maintenance_blocks WHERE room_id = %s",
            (block_data["room_id"],),
        )


def test_create_maintenance(client, maintenance_data):
    response = client.post(
        "/maintenance-blocks",
        json=maintenance_data,
    )

    assert response.status_code == 201

    result = response.json()

    assert result["id"] > 0
    assert result["room_id"] == maintenance_data["room_id"]
    assert result["reason"] == maintenance_data["reason"]


def test_get_maintenance(client, maintenance_data):
    created = client.post(
        "/maintenance-blocks",
        json=maintenance_data,
    )

    assert created.status_code == 201

    block_id = created.json()["id"]

    response = client.get(f"/maintenance-blocks/{block_id}")

    assert response.status_code == 200
    assert response.json() == created.json()


def test_filter_maintenance(client, maintenance_data):
    created = client.post(
        "/maintenance-blocks",
        json=maintenance_data,
    )

    assert created.status_code == 201

    response = client.get(
        "/maintenance-blocks",
        params={"room_id": maintenance_data["room_id"]},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == created.json()["id"]


def test_update_maintenance(client, maintenance_data):
    created = client.post(
        "/maintenance-blocks",
        json=maintenance_data,
    )

    assert created.status_code == 201

    block_id = created.json()["id"]

    response = client.patch(
        f"/maintenance-blocks/{block_id}",
        json={"reason": "Замена оборудования"},
    )

    assert response.status_code == 200
    assert response.json()["reason"] == "Замена оборудования"


def test_overlapping_maintenance(client, maintenance_data):
    first = client.post(
        "/maintenance-blocks",
        json=maintenance_data,
    )

    second = client.post(
        "/maintenance-blocks",
        json=maintenance_data,
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["code"] == "MAINTENANCE_CONFLICT"


def test_adjacent_maintenance(client, maintenance_data):
    first = client.post(
        "/maintenance-blocks",
        json=maintenance_data,
    )

    assert first.status_code == 201

    start = datetime.fromisoformat(maintenance_data["ends_at"])

    second_data = {
        **maintenance_data,
        "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(hours=2)).isoformat(),
    }

    second = client.post(
        "/maintenance-blocks",
        json=second_data,
    )

    assert second.status_code == 201


def test_invalid_maintenance_period(client, maintenance_data):
    maintenance_data["ends_at"] = maintenance_data["starts_at"]

    response = client.post(
        "/maintenance-blocks",
        json=maintenance_data,
    )

    assert response.status_code == 422


def test_empty_maintenance_reason(client, maintenance_data):
    maintenance_data["reason"] = "   "

    response = client.post(
        "/maintenance-blocks",
        json=maintenance_data,
    )

    assert response.status_code == 422


def test_maintenance_trigger_installed(client):
    query = """
        SELECT EXISTS (
            SELECT 1
            FROM pg_trigger
            WHERE tgname = 'maintenance_check_bookings'
                AND tgrelid = 'public.maintenance_blocks'::regclass
                AND NOT tgisinternal
                AND tgenabled IN ('O', 'A')
        ) AS installed;
    """

    with get_connection() as conn:
        result = conn.execute(query).fetchone()

    assert result["installed"] is True