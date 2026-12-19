from uuid import uuid4

import pytest

pytestmark = pytest.mark.usefixtures("catalog_admin_access")

@pytest.fixture
def branch_data():
    return {
        "name": f"Тестовый филиал {uuid4().hex[:8]}",
        "address": "Москва, ул. Тверская, д. 10",
        "time_zone": "Europe/Moscow",
    }


@pytest.fixture
def created_branch(client, branch_data):
    response = client.post("/branches", json=branch_data)

    assert response.status_code == 201

    branch = response.json()

    yield branch

    client.delete(f"/branches/{branch['id']}")


def test_create_branch(created_branch, branch_data):
    assert created_branch["id"] > 0
    assert created_branch["name"] == branch_data["name"]
    assert created_branch["address"] == branch_data["address"]
    assert created_branch["time_zone"] == branch_data["time_zone"]


def test_get_branches(client, created_branch):
    response = client.get(
        "/branches",
        params={"name": created_branch["name"]},
    )

    assert response.status_code == 200

    branches = response.json()

    assert isinstance(branches, list)
    assert len(branches) == 1
    assert branches[0]["id"] == created_branch["id"]


def test_get_branch_by_id(client, created_branch):
    branch_id = created_branch["id"]

    response = client.get(f"/branches/{branch_id}")

    assert response.status_code == 200
    assert response.json() == created_branch


def test_update_branch(client, created_branch):
    branch_id = created_branch["id"]

    updated_data = {
        "name": f"Обновлённый филиал {uuid4().hex[:8]}",
    }

    response = client.patch(
        f"/branches/{branch_id}",
        json=updated_data,
    )

    assert response.status_code == 200

    updated_branch = response.json()

    assert updated_branch["name"] == updated_data["name"]
    assert updated_branch["address"] == created_branch["address"]
    assert updated_branch["time_zone"] == created_branch["time_zone"]


def test_delete_branch(client, created_branch):
    branch_id = created_branch["id"]

    response = client.delete(f"/branches/{branch_id}")

    assert response.status_code == 204

    response = client.get(f"/branches/{branch_id}")

    assert response.status_code == 404


def test_create_branch_empty_name(client, branch_data):
    branch_data["name"] = "   "

    response = client.post("/branches", json=branch_data)

    assert response.status_code == 422


def test_create_branch_invalid_time_zone(client, branch_data):
    branch_data["time_zone"] = "Invalid/Zone"

    response = client.post("/branches", json=branch_data)

    assert response.status_code == 422


def test_update_branch_empty_data(client, created_branch):
    branch_id = created_branch["id"]

    response = client.patch(f"/branches/{branch_id}", json={})

    assert response.status_code == 422


def test_invalid_branch_id(client):
    response = client.get("/branches/-1")

    assert response.status_code == 422


def test_invalid_pagination(client):
    response = client.get("/branches", params={"limit": 0})

    assert response.status_code == 422


def test_invalid_sorting(client):
    response = client.get(
        "/branches",
        params={"sort_by": "invalid_column"},
    )

    assert response.status_code == 422