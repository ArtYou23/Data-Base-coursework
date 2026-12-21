from uuid import uuid4

import pytest

pytestmark = pytest.mark.usefixtures("catalog_admin_access")

@pytest.mark.parametrize(
    "endpoint, data, update_data",
    [
        (
            "/room-types",
            {"description": "Тестовое описание"},
            {"description": "Новое описание"},
        ),
        (
            "/equipment",
            {"unit": "шт."},
            {"unit": "комплект"},
        ),
        (
            "/services",
            {"base_price": "500.00", "is_active": True},
            {"is_active": False},
        ),
    ],
)
def test_catalog_crud(client, endpoint, data, update_data):
    name = f"Тест {uuid4().hex[:8]}"

    payload = {
        "name": name,
        **data,
    }

    response = client.post(endpoint, json=payload)

    assert response.status_code == 201

    created = response.json()
    item_id = created["id"]

    try:
        assert created["name"] == name

        response = client.get(f"{endpoint}/{item_id}")

        assert response.status_code == 200
        assert response.json() == created

        response = client.get(
            endpoint,
            params={"name": name},
        )

        assert response.status_code == 200
        assert len(response.json()) == 1
        assert response.json()[0]["id"] == item_id

        response = client.patch(
            f"{endpoint}/{item_id}",
            json=update_data,
        )

        assert response.status_code == 200

        updated = response.json()

        for field, value in update_data.items():
            assert updated[field] == value

        assert updated["name"] == name

        response = client.delete(f"{endpoint}/{item_id}")

        assert response.status_code == 204

        response = client.get(f"{endpoint}/{item_id}")

        assert response.status_code == 404

    finally:
        client.delete(f"{endpoint}/{item_id}")


@pytest.mark.parametrize(
    "endpoint, data",
    [
        (
            "/room-types",
            {"name": ""},
        ),
        (
            "/equipment",
            {"name": "Проектор", "unit": ""},
        ),
        (
            "/services",
            {"name": "Кофе", "base_price": -100},
        ),
    ],
)
def test_catalog_invalid_data(client, endpoint, data):
    response = client.post(endpoint, json=data)

    assert response.status_code == 422


@pytest.mark.parametrize(
    "endpoint",
    [
        "/room-types",
        "/equipment",
        "/services",
    ],
)
def test_catalog_invalid_limit(client, endpoint):
    response = client.get(
        endpoint,
        params={"limit": -1},
    )

    assert response.status_code == 422