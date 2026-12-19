import pytest

from app.dependencies import get_current_user_id
from app.main import app


CATALOG_ENDPOINTS = [
    "/branches",
    "/room-types",
    "/equipment",
    "/services",
    "/rooms",
    "/tariffs",
]


@pytest.mark.parametrize("endpoint", CATALOG_ENDPOINTS)
def test_unauthorized_catalog_read(client, endpoint):
    response = client.get(endpoint)

    assert response.status_code == 401, response.text


@pytest.mark.parametrize("endpoint", CATALOG_ENDPOINTS)
def test_client_can_read_catalog(authorized_client, endpoint):
    response = authorized_client.get(endpoint)

    assert response.status_code == 200, response.text


@pytest.mark.parametrize("endpoint", CATALOG_ENDPOINTS)
def test_client_cannot_create_catalog(
    authorized_client,
    endpoint,
):
    response = authorized_client.post(endpoint, json={})

    assert response.status_code == 403, response.text


@pytest.mark.parametrize("endpoint", CATALOG_ENDPOINTS)
def test_client_cannot_update_catalog(
    authorized_client,
    endpoint,
):
    response = authorized_client.patch(
        f"{endpoint}/1",
        json={},
    )

    assert response.status_code == 403, response.text


@pytest.mark.parametrize("endpoint", CATALOG_ENDPOINTS)
def test_client_cannot_delete_catalog(
    authorized_client,
    endpoint,
):
    response = authorized_client.delete(
        f"{endpoint}/9223372036854775807"
    )

    assert response.status_code == 403, response.text


@pytest.mark.parametrize("endpoint", CATALOG_ENDPOINTS)
def test_admin_can_read_catalog(admin_client, endpoint):
    response = admin_client.get(endpoint)

    assert response.status_code == 200, response.text


def test_manager_can_view_rooms(manager_client):
    response = manager_client.get("/rooms")

    assert response.status_code == 200


@pytest.mark.parametrize(
    "endpoint",
    [
        "/branches",
        "/room-types",
        "/equipment",
        "/services",
        "/tariffs",
        "/bookings",
        "/payments",
        "/maintenance-blocks",
    ],
)
def test_manager_cannot_access_operational_data(
    manager_client,
    endpoint,
):
    response = manager_client.get(endpoint)

    assert response.status_code == 403, response.text


def test_manager_cannot_create_room(
    manager_client,
    room_data,
):
    response = manager_client.post(
        "/rooms",
        json=room_data,
    )

    assert response.status_code == 403


def test_manager_cannot_search_available_rooms(
    manager_client,
    booking_data,
):
    response = manager_client.get(
        "/rooms/available",
        params={
            "starts_at": booking_data["starts_at"],
            "ends_at": booking_data["ends_at"],
            "guest_count": 4,
        },
    )

    assert response.status_code == 403


def test_admin_cannot_create_booking(
    admin_client,
    booking_data,
):
    response = admin_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 403


def test_manager_cannot_create_booking(
    manager_client,
    booking_data,
):
    response = manager_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 403


def test_admin_can_view_client_booking(
    created_booking,
    admin_client,
):
    response = admin_client.get(
        f"/bookings/{created_booking['id']}"
    )

    assert response.status_code == 200, response.text
    assert response.json()["id"] == created_booking["id"]


def test_admin_can_filter_client_bookings(
    created_booking,
    admin_client,
):
    response = admin_client.get(
        "/bookings",
        params={
            "user_id": created_booking["user_id"],
        },
    )

    assert response.status_code == 200

    bookings = response.json()

    assert any(
        booking["id"] == created_booking["id"]
        for booking in bookings
    )

    assert all(
        booking["user_id"] == created_booking["user_id"]
        for booking in bookings
    )


def test_client_cannot_filter_other_users_bookings(
    authorized_client,
    booking_dependencies,
):
    response = authorized_client.get(
        "/bookings",
        params={
            "user_id": booking_dependencies["user_id"] + 1,
        },
    )

    assert response.status_code == 403


def test_client_cannot_complete_booking(
    authorized_client,
    created_booking,
):
    response = authorized_client.post(
        f"/bookings/{created_booking['id']}/complete"
    )

    assert response.status_code == 403


def test_inactive_user_cannot_read_catalog(
    authorized_client,
    booking_connection,
    booking_dependencies,
):
    booking_connection.execute(
        """
        UPDATE users
        SET is_active = FALSE
        WHERE id = %s
        """,
        (booking_dependencies["user_id"],),
    )

    response = authorized_client.get("/rooms")

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"

def test_client_cannot_cancel_another_booking(
    authorized_client,
    created_booking,
    booking_connection,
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
            f"other-{created_booking['id']}@example.com",
            "test_password_hash",
            "client",
        ),
    ).fetchone()

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user_id,
        lambda: other_user["id"],
    )

    response = authorized_client.post(
        f"/bookings/{created_booking['id']}/cancel"
    )

    assert response.status_code == 403

    booking = booking_connection.execute(
        """
        SELECT status
        FROM bookings
        WHERE id = %s
        """,
        (created_booking["id"],),
    ).fetchone()

    assert booking["status"] == "pending"


def test_public_health_check(client):
    response = client.get("/health")

    assert response.status_code == 200