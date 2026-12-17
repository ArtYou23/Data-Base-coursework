from contextlib import ExitStack
from uuid import uuid4

import pytest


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


def test_create_room(created_room, room_data):
    assert created_room["name"] == room_data["name"]
    assert created_room["capacity"] == 10
    assert created_room["status"] == "inactive"


def test_get_room(client, created_room):
    response = client.get(f"/rooms/{created_room['id']}")

    assert response.status_code == 200
    assert response.json() == created_room


def test_update_room(client, created_room):
    response = client.patch(
        f"/rooms/{created_room['id']}",
        json={"capacity": 20},
    )

    assert response.status_code == 200
    assert response.json()["capacity"] == 20
    assert response.json()["name"] == created_room["name"]


def test_delete_room(client, created_room):
    room_id = created_room["id"]

    response = client.delete(f"/rooms/{room_id}")

    assert response.status_code == 204

    response = client.get(f"/rooms/{room_id}")

    assert response.status_code == 404


def test_room_filter(client, created_room):
    response = client.get(
        "/rooms",
        params={
            "branch_id": created_room["branch_id"],
            "capacity_min": 5,
            "price_max": 2000,
        },
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == created_room["id"]


def test_room_filter_no_results(client, created_room):
    response = client.get(
        "/rooms",
        params={
            "branch_id": created_room["branch_id"],
            "capacity_min": 100,
        },
    )

    assert response.status_code == 200
    assert response.json() == []


def test_room_equipment(client, created_room, room_dependencies):
    room_id = created_room["id"]
    equipment_id = room_dependencies["equipment_id"]

    url = f"/rooms/{room_id}/equipment/{equipment_id}"

    response = client.put(url, json={"quantity": 2})

    assert response.status_code == 200
    assert response.json()["quantity"] == 2

    response = client.put(url, json={"quantity": 5})

    assert response.status_code == 200
    assert response.json()["quantity"] == 5

    response = client.get(f"/rooms/{room_id}/equipment")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["quantity"] == 5

    response = client.delete(url)

    assert response.status_code == 204

    response = client.get(f"/rooms/{room_id}/equipment")

    assert response.json() == []


@pytest.mark.parametrize(
    "field, value",
    [
        ("capacity", 0),
        ("capacity", -1),
        ("base_hourly_price", -100),
        ("name", ""),
        ("branch_id", -1),
    ],
)
def test_invalid_room_data(client, room_data, field, value):
    room_data[field] = value

    response = client.post("/rooms", json=room_data)

    assert response.status_code == 422


def test_invalid_equipment_quantity(
    client,
    created_room,
    room_dependencies,
):
    room_id = created_room["id"]
    equipment_id = room_dependencies["equipment_id"]

    response = client.put(
        f"/rooms/{room_id}/equipment/{equipment_id}",
        json={"quantity": 0},
    )

    assert response.status_code == 422