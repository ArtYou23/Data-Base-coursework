import pytest

from auth_helpers import auth_client, make_user, bearer, login, assert_safe_user


def test_client_can_read_and_update_self(auth_client, make_user):
    client, _ = auth_client
    user = make_user()
    headers = bearer(client, user)
    url = f"/users/{user['id']}"
    result = client.get(url, headers=headers)
    assert result.status_code == 200
    assert_safe_user(result.json())
    result = client.patch(url, headers=headers, json={"full_name": "Новое имя"})
    assert result.status_code == 200
    assert result.json()["full_name"] == "Новое имя"
    assert client.get("/auth/me", headers=headers).json()["full_name"] == "Новое имя"


def test_client_cannot_list_read_or_update_others(auth_client, make_user):
    client, _ = auth_client
    user, other = make_user(), make_user()
    headers = bearer(client, user)
    url = f"/users/{other['id']}"
    assert client.get("/users", headers=headers).status_code == 403
    assert client.get(url, headers=headers).status_code == 403
    assert client.patch(url, headers=headers, json={"full_name": "Чужое имя"}).status_code == 403
    assert client.patch(url + "/deactivate", headers=headers).status_code == 403


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_staff_can_list_and_read_users(auth_client, make_user, role):
    client, _ = auth_client
    staff, other = make_user(role=role), make_user()
    headers = bearer(client, staff)
    result = client.get("/users", headers=headers,
                        params={"search": other["email"], "role": "client",
                                "is_active": "true", "sort_by": "email", "order": "desc", "limit": 1})
    assert result.status_code == 200, result.text
    assert len(result.json()) == 1 and result.json()[0] == other
    assert_safe_user(result.json()[0])
    assert client.get(f"/users/{other['id']}", headers=headers).json() == other


def test_manager_cannot_manage_other_accounts(auth_client, make_user):
    client, _ = auth_client
    manager, other = make_user(role="manager"), make_user()
    headers = bearer(client, manager)
    url = f"/users/{other['id']}"
    assert client.patch(url, headers=headers, json={"role": "admin"}).status_code == 403
    assert client.patch(url + "/deactivate", headers=headers).status_code == 403


def test_admin_can_edit_role_and_old_token_uses_current_role(auth_client, make_user):
    client, _ = auth_client
    admin, other = make_user(role="admin"), make_user()
    admin_headers, other_headers = bearer(client, admin), bearer(client, other)
    url = f"/users/{other['id']}"
    assert client.get("/users", headers=other_headers).status_code == 403
    result = client.patch(url, headers=admin_headers, json={"role": "manager"})
    assert result.status_code == 200
    assert result.json()["role"] == "manager"
    assert client.get("/users", headers=other_headers).status_code == 200
    assert client.patch(url, headers=admin_headers, json={"role": "client"}).status_code == 200
    assert client.get("/users", headers=other_headers).status_code == 403


@pytest.mark.parametrize("role", ["client", "manager", "admin"])
def test_no_self_role_change(auth_client, make_user, role):
    client, _ = auth_client
    user = make_user(role=role)
    headers = bearer(client, user)
    result = client.patch(f"/users/{user['id']}", headers=headers, json={"role": "admin"})
    assert result.status_code == 403
    assert client.get("/auth/me", headers=headers).json()["role"] == role


def test_admin_deactivates_account(auth_client, make_user):
    client, _ = auth_client
    admin, other = make_user(role="admin"), make_user()
    admin_headers, other_headers = bearer(client, admin), bearer(client, other)
    url = f"/users/{other['id']}/deactivate"
    result = client.patch(url, headers=admin_headers)
    assert result.status_code == 200
    assert result.json()["is_active"] is False
    assert_safe_user(result.json())
    assert client.get("/auth/me", headers=other_headers).status_code == 401
    assert login(client, other["email"]).status_code == 401
    assert client.patch(url, headers=admin_headers).status_code == 200


def test_admin_cannot_deactivate_self(auth_client, make_user):
    client, _ = auth_client
    admin = make_user(role="admin")
    assert client.patch(f"/users/{admin['id']}/deactivate",
                        headers=bearer(client, admin)).status_code == 403


@pytest.mark.parametrize("payload", [{}, {"full_name": None}, {"full_name": "   "},
                                     {"role": "superuser"}, {"is_active": True},
                                     {"password_hash": "test"}])
def test_invalid_update(auth_client, make_user, payload):
    client, _ = auth_client
    user = make_user()
    result = client.patch(f"/users/{user['id']}", headers=bearer(client, user), json=payload)
    assert result.status_code == 422


def test_conflicting_email_update(auth_client, make_user):
    client, _ = auth_client
    user, other = make_user(), make_user()
    result = client.patch(f"/users/{user['id']}", headers=bearer(client, user),
                          json={"email": other["email"].upper()})
    assert result.status_code == 409


def test_not_found_and_invalid_id(auth_client, make_user):
    client, _ = auth_client
    admin = make_user(role="admin")
    headers = bearer(client, admin)
    assert client.get("/users/9223372036854775807", headers=headers).status_code == 404
    assert client.patch("/users/9223372036854775807", headers=headers,
                        json={"full_name": "Имя"}).status_code == 404
    assert client.get("/users/0", headers=headers).status_code == 422


def test_users_requires_token(auth_client):
    client, _ = auth_client
    assert client.get("/users").status_code == 401
    assert client.get("/users/1").status_code == 401
    assert client.patch("/users/1", json={"full_name": "Имя"}).status_code == 401
