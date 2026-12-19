import pytest

pytestmark = pytest.mark.usefixtures("catalog_admin_access")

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