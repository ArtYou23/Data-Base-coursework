from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.database import get_connection

pytestmark = pytest.mark.usefixtures("catalog_admin_access")

@pytest.fixture
def created_tariff(client):
    payload = {
        "name": f"Тариф {uuid4().hex[:8]}",
        "min_duration_minutes": 60,
        "is_active": True,
    }

    response = client.post("/tariffs", json=payload)

    assert response.status_code == 201

    tariff = response.json()

    yield tariff

    with get_connection() as conn:
        if conn.info.dbname != "coworking_test":
            raise RuntimeError("Ожидалось подключение к тестовой БД")

        conn.execute(
            "DELETE FROM tariff_rates WHERE tariff_id = %s",
            (tariff["id"],),
        )

        conn.execute(
            "DELETE FROM tariffs WHERE id = %s",
            (tariff["id"],),
        )


@pytest.fixture
def rate_data():
    now = datetime.now(timezone.utc)

    return {
        "valid_from": (now - timedelta(days=1)).isoformat(),
        "valid_until": (now + timedelta(days=1)).isoformat(),
        "price_multiplier": "1.250",
    }


def test_create_tariff(created_tariff):
    assert created_tariff["id"] > 0
    assert created_tariff["min_duration_minutes"] == 60
    assert created_tariff["is_active"] is True


def test_get_tariff(client, created_tariff):
    response = client.get(f"/tariffs/{created_tariff['id']}")

    assert response.status_code == 200
    assert response.json() == created_tariff


def test_update_tariff(client, created_tariff):
    response = client.patch(
        f"/tariffs/{created_tariff['id']}",
        json={"min_duration_minutes": 120},
    )

    assert response.status_code == 200
    assert response.json()["min_duration_minutes"] == 120


def test_delete_tariff(client, created_tariff):
    response = client.delete(f"/tariffs/{created_tariff['id']}")

    assert response.status_code == 204


def test_create_rate(client, created_tariff, rate_data):
    response = client.post(
        f"/tariffs/{created_tariff['id']}/rates",
        json=rate_data,
    )

    assert response.status_code == 201
    assert response.json()["tariff_id"] == created_tariff["id"]

    multiplier = Decimal(response.json()["price_multiplier"])

    assert multiplier == Decimal("1.250")


def test_current_rate(client, created_tariff, rate_data):
    tariff_id = created_tariff["id"]

    created = client.post(
        f"/tariffs/{tariff_id}/rates",
        json=rate_data,
    )

    assert created.status_code == 201

    response = client.get(
        f"/tariffs/{tariff_id}/rates/current"
    )

    assert response.status_code == 200
    assert response.json()["id"] == created.json()["id"]


def test_missing_current_rate(client, created_tariff):
    response = client.get(
        f"/tariffs/{created_tariff['id']}/rates/current"
    )

    assert response.status_code == 404


def test_overlapping_rates(client, created_tariff, rate_data):
    url = f"/tariffs/{created_tariff['id']}/rates"

    first = client.post(url, json=rate_data)
    second = client.post(url, json=rate_data)

    assert first.status_code == 201
    assert second.status_code == 409


def test_adjacent_rates(client, created_tariff, rate_data):
    url = f"/tariffs/{created_tariff['id']}/rates"

    first = client.post(url, json=rate_data)

    next_rate = {
        "valid_from": rate_data["valid_until"],
        "valid_until": None,
        "price_multiplier": "1.500",
    }

    second = client.post(url, json=next_rate)

    assert first.status_code == 201
    assert second.status_code == 201

    history = client.get(url)

    assert history.status_code == 200
    assert len(history.json()) == 2


def test_invalid_rate_period(client, created_tariff, rate_data):
    rate_data["valid_until"] = rate_data["valid_from"]

    response = client.post(
        f"/tariffs/{created_tariff['id']}/rates",
        json=rate_data,
    )

    assert response.status_code == 422


def test_invalid_multiplier(client, created_tariff, rate_data):
    rate_data["price_multiplier"] = -1

    response = client.post(
        f"/tariffs/{created_tariff['id']}/rates",
        json=rate_data,
    )

    assert response.status_code == 422


def test_close_rate(client, created_tariff, rate_data):
    tariff_id = created_tariff["id"]
    rate_data["valid_until"] = None

    created = client.post(
        f"/tariffs/{tariff_id}/rates",
        json=rate_data,
    )

    assert created.status_code == 201

    rate_id = created.json()["id"]

    end_date = datetime.now(timezone.utc) + timedelta(days=2)

    response = client.patch(
        f"/tariffs/{tariff_id}/rates/{rate_id}/close",
        json={"valid_until": end_date.isoformat()},
    )

    assert response.status_code == 200
    assert response.json()["valid_until"] is not None


def test_delete_tariff_with_rates(client, created_tariff, rate_data):
    tariff_id = created_tariff["id"]

    created = client.post(
        f"/tariffs/{tariff_id}/rates",
        json=rate_data,
    )

    assert created.status_code == 201

    response = client.delete(f"/tariffs/{tariff_id}")

    assert response.status_code == 409