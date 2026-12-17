import pytest
from fastapi.testclient import TestClient
from contextlib import ExitStack
from uuid import uuid4

from app.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("POSTGRES_DB", "coworking_test")

    with TestClient(app) as test_client:
        yield test_client

@pytest.fixture
def room_dependencies(client):
    suffix = uuid4().hex[:8]

    with ExitStack() as stack:
        branch = client.post(
            "/branches",
            json={
                "name": f"Филиал {suffix}",
                "address": "Москва",
                "time_zone": "Europe/Moscow",
            },
        )

        assert branch.status_code == 201

        branch_id = branch.json()["id"]
        stack.callback(client.delete, f"/branches/{branch_id}")

        room_type = client.post(
            "/room-types",
            json={"name": f"Тип {suffix}"},
        )

        assert room_type.status_code == 201

        room_type_id = room_type.json()["id"]
        stack.callback(client.delete, f"/room-types/{room_type_id}")

        equipment = client.post(
            "/equipment",
            json={
                "name": f"Проектор {suffix}",
                "unit": "шт.",
            },
        )

        assert equipment.status_code == 201

        equipment_id = equipment.json()["id"]
        stack.callback(client.delete, f"/equipment/{equipment_id}")

        yield {
            "branch_id": branch_id,
            "room_type_id": room_type_id,
            "equipment_id": equipment_id,
        }


@pytest.fixture
def room_data(room_dependencies):
    return {
        "branch_id": room_dependencies["branch_id"],
        "room_type_id": room_dependencies["room_type_id"],
        "name": f"Переговорная {uuid4().hex[:8]}",
        "capacity": 10,
        "base_hourly_price": "1500.00",
    }


@pytest.fixture
def created_room(client, room_data):
    response = client.post("/rooms", json=room_data)

    assert response.status_code == 201

    room = response.json()

    yield room

    client.delete(f"/rooms/{room['id']}")
