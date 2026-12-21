import secrets
from contextlib import contextmanager
from uuid import uuid4

import pytest

from app.database import get_connection
from app.services import users as user_service


PASSWORD = "Test-only-Passphrase-42!"


@pytest.fixture
def auth_client(client, monkeypatch):
    # existing client fixture sets POSTGRES_DB=coworking_test
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_hex(32))
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "30")

    with get_connection() as conn:
        # Start a real outer transaction; each API request gets a savepoint.
        # No DB records from these tests survive, including users with changed roles.
        with conn.transaction(force_rollback=True):
            assert conn.execute("SELECT current_database() AS db").fetchone()["db"] == "coworking_test"

            @contextmanager
            def test_connection():
                with conn.transaction():
                    yield conn

            monkeypatch.setattr(user_service, "get_connection", test_connection)
            yield client, conn


@pytest.fixture
def make_user(auth_client):
    client, conn = auth_client

    def create(role="client", active=True):
        data = {
            "full_name": "Тестовый пользователь",
            "email": f"auth-{uuid4().hex}@example.com",
            "password": PASSWORD,
        }
        response = client.post("/auth/register", json=data)
        assert response.status_code == 201, response.text
        user = response.json()
        assert user["role"] == "client"
        if role != "client" or not active:
            # Fixture-only role assignment in the isolated test database.
            conn.execute("UPDATE users SET role = %s, is_active = %s WHERE id = %s",
                         (role, active, user["id"]))
        user.update(role=role, is_active=active)
        return user

    return create


def login(client, email, password=PASSWORD):
    return client.post("/auth/login", data={"username": email, "password": password})


def bearer(client, user):
    response = login(client, user["email"])
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def assert_safe_user(user):
    assert set(user) == {"id", "full_name", "email", "role", "is_active", "created_at"}
