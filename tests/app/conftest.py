import os
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app import dependencies
from app.dependencies import get_current_user_id
from app.main import app
from app.services import bookings as booking_service
from app.services import maintenance as maintenance_service
from app.services import payments as payment_service
from app.services import rooms as room_service

def get_test_admin_connection():
    return psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname="coworking_test",
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        row_factory=dict_row,
        connect_timeout=5,
    )

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("POSTGRES_DB", "coworking_test")

    with TestClient(app) as test_client:
        yield test_client

@pytest.fixture
def catalog_admin(client):
    with get_test_admin_connection() as connection:
        user = connection.execute(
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
                "Администратор справочников",
                f"catalog-admin-{uuid4().hex}@example.com",
                "test_password_hash",
                "admin",
            ),
        ).fetchone()

    try:
        yield user["id"]
    finally:
        with get_test_admin_connection() as connection:
            connection.execute(
                "DELETE FROM users WHERE id = %s",
                (user["id"],),
            )


@pytest.fixture
def catalog_admin_access(catalog_admin):
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(
            app.dependency_overrides,
            get_current_user_id,
            lambda: catalog_admin,
        )

        yield


@pytest.fixture
def catalog_request(client, catalog_admin):
    def request(method: str, url: str, **kwargs):
        with pytest.MonkeyPatch.context() as patch:
            patch.setitem(
                app.dependency_overrides,
                get_current_user_id,
                lambda: catalog_admin,
            )

            return client.request(
                method,
                url,
                **kwargs,
            )

    return request

@pytest.fixture
def room_dependencies(catalog_request):
    suffix = uuid4().hex[:8]

    with ExitStack() as stack:
        branch = catalog_request(
            "POST",
            "/branches",
            json={
                "name": f"Филиал {suffix}",
                "address": "Москва",
                "time_zone": "Europe/Moscow",
            },
        )

        assert branch.status_code == 201, branch.text

        branch_id = branch.json()["id"]

        stack.callback(
            catalog_request,
            "DELETE",
            f"/branches/{branch_id}",
        )

        room_type = catalog_request(
            "POST",
            "/room-types",
            json={"name": f"Тип {suffix}"},
        )

        assert room_type.status_code == 201, room_type.text

        room_type_id = room_type.json()["id"]

        stack.callback(
            catalog_request,
            "DELETE",
            f"/room-types/{room_type_id}",
        )

        equipment = catalog_request(
            "POST",
            "/equipment",
            json={
                "name": f"Проектор {suffix}",
                "unit": "шт.",
            },
        )

        assert equipment.status_code == 201, equipment.text

        equipment_id = equipment.json()["id"]

        stack.callback(
            catalog_request,
            "DELETE",
            f"/equipment/{equipment_id}",
        )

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
def created_room(catalog_request, room_data):
    response = catalog_request(
        "POST",
        "/rooms",
        json=room_data,
    )

    assert response.status_code == 201, response.text

    room = response.json()

    yield room

    response = catalog_request(
        "DELETE",
        f"/rooms/{room['id']}",
    )

    assert response.status_code in {200, 204, 404}, response.text

@pytest.fixture
def booking_connection(client, created_room):
    with get_test_admin_connection() as connection:
        with connection.transaction(force_rollback=True):

            @contextmanager
            def test_connection():
                with connection.transaction():
                    connection.execute(
                        "SET LOCAL ROLE coworking_app"
                    )

                    yield connection

                    connection.execute("RESET ROLE")

            with pytest.MonkeyPatch.context() as patch:
                for module in (
                    booking_service,
                    payment_service,
                    room_service,
                    maintenance_service,
                    dependencies,
                ):
                    patch.setattr(
                        module,
                        "get_connection",
                        test_connection,
                    )

                yield connection

@pytest.fixture
def booking_dependencies(
    booking_connection,
    created_room,
):
    connection = booking_connection
    unique_id = uuid4().hex

    user = connection.execute(
        """
        INSERT INTO users (
            full_name,
            email,
            password_hash
        )
        VALUES (%s, %s, %s)
        RETURNING id
        """,
        (
            "Тестовый пользователь",
            f"{unique_id}@example.com",
            "test_password_hash",
        ),
    ).fetchone()

    room = connection.execute(
        """
        UPDATE rooms
        SET
            status = 'active',
            capacity = 10,
            base_hourly_price = 1000
        WHERE id = %s
        RETURNING id
        """,
        (created_room["id"],),
    ).fetchone()

    tariff = connection.execute(
        """
        INSERT INTO tariffs (
            name,
            min_duration_minutes,
            is_active
        )
        VALUES (%s, %s, %s)
        RETURNING id
        """,
        (
            f"Тестовый тариф {unique_id}",
            60,
            True,
        ),
    ).fetchone()

    rate = connection.execute(
        """
        INSERT INTO tariff_rates (
            tariff_id,
            valid_from,
            price_multiplier
        )
        VALUES (%s, %s, %s)
        RETURNING id
        """,
        (
            tariff["id"],
            datetime.now(timezone.utc) - timedelta(days=1),
            Decimal("1.250"),
        ),
    ).fetchone()

    service = connection.execute(
        """
        INSERT INTO services (
            name,
            base_price,
            is_active
        )
        VALUES (%s, %s, %s)
        RETURNING id
        """,
        (
            f"Тестовая услуга {unique_id}",
            Decimal("500.00"),
            True,
        ),
    ).fetchone()

    return {
        "user_id": user["id"],
        "room_id": room["id"],
        "tariff_id": tariff["id"],
        "tariff_rate_id": rate["id"],
        "service_id": service["id"],
    }


@pytest.fixture
def authorized_client(client, booking_dependencies):
    user_id = booking_dependencies["user_id"]

    app.dependency_overrides[get_current_user_id] = lambda: user_id

    try:
        yield client
    finally:
        app.dependency_overrides.pop(get_current_user_id, None)


@pytest.fixture
def booking_data(booking_dependencies):
    starts_at = (
        datetime.now(timezone.utc) + timedelta(days=7)
    ).replace(
        hour=10,
        minute=0,
        second=0,
        microsecond=0,
    )

    ends_at = starts_at + timedelta(hours=2)

    return {
        "room_id": booking_dependencies["room_id"],
        "tariff_id": booking_dependencies["tariff_id"],
        "starts_at": starts_at.isoformat(),
        "ends_at": ends_at.isoformat(),
        "guest_count": 4,
        "services": [
            {
                "service_id": booking_dependencies["service_id"],
                "quantity": 2,
            }
        ],
    }


@pytest.fixture
def created_booking(authorized_client, booking_data):
    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 201, response.text

    return response.json()

@pytest.fixture
def admin_user(booking_connection):
    return booking_connection.execute(
        """
        INSERT INTO users (
            full_name,
            email,
            password_hash,
            role
        )
        VALUES (%s, %s, %s, %s)
        RETURNING id, role
        """,
        (
            "Тестовый администратор",
            f"admin-{uuid4().hex}@example.com",
            "test_password_hash",
            "admin",
        ),
    ).fetchone()


@pytest.fixture
def admin_client(authorized_client, admin_user):
    previous_override = app.dependency_overrides.get(
        get_current_user_id
    )

    app.dependency_overrides[get_current_user_id] = (
        lambda: admin_user["id"]
    )

    try:
        yield authorized_client
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_current_user_id, None)
        else:
            app.dependency_overrides[get_current_user_id] = (
                previous_override
            )

@pytest.fixture
def manager_user(booking_connection):
    return booking_connection.execute(
        """
        INSERT INTO users (
            full_name,
            email,
            password_hash,
            role
        )
        VALUES (%s, %s, %s, %s)
        RETURNING id, role
        """,
        (
            "Тестовый руководитель",
            f"manager-{uuid4().hex}@example.com",
            "test_password_hash",
            "manager",
        ),
    ).fetchone()


@pytest.fixture
def manager_client(client, manager_user):
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(
            app.dependency_overrides,
            get_current_user_id,
            lambda: manager_user["id"],
        )

        yield client