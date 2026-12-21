from datetime import datetime, timedelta, timezone
from uuid import uuid4
import os

import jwt
import pytest

from app.services.auth import PASSWORD_HASH, ALGORITHM, ISSUER, AUDIENCE
from auth_helpers import auth_client, make_user, login, bearer, assert_safe_user, PASSWORD


def test_register_hashes_password(auth_client, make_user):
    client, conn = auth_client
    user = make_user()
    assert_safe_user(user)
    assert user["role"] == "client" and user["is_active"] is True
    stored = conn.execute("SELECT password_hash FROM users WHERE id = %s",
                          (user["id"],)).fetchone()["password_hash"]
    assert stored.startswith("$argon2id$")
    assert stored != PASSWORD
    assert PASSWORD_HASH.verify(PASSWORD, stored)


def test_register_normalizes_email_and_rejects_duplicate(auth_client):
    client, _ = auth_client
    email = f"CASE-{uuid4().hex}@EXAMPLE.COM"
    data = {"full_name": "  Имя  ", "email": email, "password": PASSWORD}
    response = client.post("/auth/register", json=data)
    assert response.status_code == 201
    assert response.json()["email"] == email.lower()
    assert response.json()["full_name"] == "Имя"
    data["email"] = email.lower()
    assert client.post("/auth/register", json=data).status_code == 409


@pytest.mark.parametrize("extra", [{"role": "admin"}, {"is_active": False},
                                  {"password_hash": "not-allowed"}])
def test_register_rejects_protected_fields(auth_client, extra):
    client, _ = auth_client
    response = client.post("/auth/register", json={
        "full_name": "Имя", "email": f"{uuid4().hex}@example.com",
        "password": PASSWORD, **extra,
    })
    assert response.status_code == 422
    assert PASSWORD not in response.text


def test_register_rejects_short_password_without_echo(auth_client):
    client, _ = auth_client

    invalid = "Bad123"

    response = client.post(
        "/auth/register",
        json={
            "full_name": "Имя",
            "email": f"{uuid4().hex}@example.com",
            "password": invalid,
        },
    )

    assert response.status_code == 422

    result = response.json()

    assert result["code"] == "VALIDATION_ERROR"
    assert set(result) == {"code", "message"}
    assert invalid not in response.text


def test_register_rejects_invalid_email(auth_client):
    client, _ = auth_client
    response = client.post("/auth/register", json={
        "full_name": "Имя", "email": "not-an-email", "password": PASSWORD,
    })
    assert response.status_code == 422


def test_login_and_me(auth_client, make_user):
    client, _ = auth_client
    user = make_user()
    response = login(client, user["email"].upper())
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    token = response.json()
    assert token["token_type"] == "bearer"
    payload = jwt.decode(token["access_token"], os.environ["JWT_SECRET_KEY"],
                         algorithms=[ALGORITHM], audience=AUDIENCE, issuer=ISSUER)
    assert payload["sub"] == str(user["id"])
    assert "password" not in payload and "password_hash" not in payload and "role" not in payload
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token['access_token']}"})
    assert me.status_code == 200
    assert me.json() == user


def test_login_incorrect_and_unknown_email(auth_client, make_user):
    client, _ = auth_client
    user = make_user()
    wrong = login(client, user["email"], "incorrect-password")
    unknown = login(client, f"{uuid4().hex}@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.headers["www-authenticate"] == "Bearer"


def test_me_requires_token(auth_client):
    client, _ = auth_client
    response = client.get("/auth/me")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_invalid_and_wrong_signature_tokens(auth_client, make_user):
    client, _ = auth_client
    user = make_user()
    now = datetime.now(timezone.utc)
    token = jwt.encode({"sub": str(user["id"]), "iss": ISSUER, "aud": AUDIENCE,
                        "iat": now, "exp": now + timedelta(minutes=30), "type": "access"},
                       "x" * 64, algorithm=ALGORITHM)
    for invalid in ("invalid-token", token):
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {invalid}"}).status_code == 401


def test_expired_token(auth_client, make_user):
    client, _ = auth_client
    user = make_user()
    now = datetime.now(timezone.utc)
    token = jwt.encode({"sub": str(user["id"]), "iss": ISSUER, "aud": AUDIENCE,
                        "iat": now - timedelta(minutes=40),
                        "exp": now - timedelta(minutes=10), "type": "access"},
                       os.environ["JWT_SECRET_KEY"], algorithm=ALGORITHM)
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_missing_claims_and_wrong_audience(auth_client, make_user):
    client, _ = auth_client
    user = make_user()
    now = datetime.now(timezone.utc)
    for claims in (
        {"sub": str(user["id"])},
        {"sub": str(user["id"]), "iss": ISSUER, "aud": "other-app", "iat": now,
         "exp": now + timedelta(minutes=10), "type": "access"},
    ):
        token = jwt.encode(claims, os.environ["JWT_SECRET_KEY"], algorithm=ALGORITHM)
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_inactive_user_cannot_login_or_use_old_token(auth_client, make_user):
    client, conn = auth_client
    user = make_user()
    headers = bearer(client, user)
    conn.execute("UPDATE users SET is_active = FALSE WHERE id = %s", (user["id"],))
    assert login(client, user["email"]).status_code == 401
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_legacy_invalid_hash_rejected(auth_client, make_user):
    client, conn = auth_client
    user = make_user()
    conn.execute("UPDATE users SET password_hash = %s WHERE id = %s",
                 ("test_password_hash", user["id"]))
    assert login(client, user["email"]).status_code == 401


def test_missing_secret_fails_closed(auth_client, make_user, monkeypatch):
    client, _ = auth_client
    user = make_user()
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    assert login(client, user["email"]).status_code == 503


def test_swagger_oauth2_security_scheme(auth_client):
    client, _ = auth_client
    spec = client.get("/openapi.json").json()
    scheme = spec["components"]["securitySchemes"]["OAuth2PasswordBearer"]
    assert scheme["flows"]["password"]["tokenUrl"] == "/auth/login"
    assert spec["paths"]["/auth/me"]["get"]["security"]
    assert "application/x-www-form-urlencoded" in spec["paths"]["/auth/login"]["post"]["requestBody"]["content"]

def test_jwt_client_can_read_rooms(auth_client, make_user):
    client, _ = auth_client

    user = make_user()
    headers = bearer(client, user)

    response = client.get(
        "/rooms",
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert isinstance(response.json(), list)


def test_jwt_client_cannot_access_reports(auth_client, make_user):
    client, _ = auth_client

    user = make_user()
    headers = bearer(client, user)

    response = client.get(
        "/reports/occupancy",
        headers=headers,
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_jwt_client_cannot_create_branch(auth_client, make_user):
    client, _ = auth_client

    user = make_user()
    headers = bearer(client, user)

    response = client.post(
        "/branches",
        headers=headers,
        json={
            "name": f"Филиал {uuid4().hex}",
            "address": "Москва",
            "time_zone": "Europe/Moscow",
        },
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_jwt_report_access(auth_client, make_user, role):
    client, _ = auth_client

    user = make_user(role=role)
    headers = bearer(client, user)

    response = client.get(
        "/reports/occupancy",
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert isinstance(response.json(), list)


def test_jwt_manager_cannot_read_bookings(auth_client, make_user):
    client, _ = auth_client

    user = make_user(role="manager")
    headers = bearer(client, user)

    response = client.get(
        "/bookings",
        headers=headers,
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_jwt_role_change_applies_immediately(auth_client, make_user):
    client, connection = auth_client

    user = make_user(role="admin")
    headers = bearer(client, user)

    response = client.get(
        "/reports/occupancy",
        headers=headers,
    )

    assert response.status_code == 200, response.text

    connection.execute(
        "UPDATE users SET role = 'client' WHERE id = %s",
        (user["id"],),
    )

    response = client.get(
        "/reports/occupancy",
        headers=headers,
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
