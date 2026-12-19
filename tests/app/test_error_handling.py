import psycopg
import pytest

from fastapi.testclient import TestClient

from app import main
from app.main import app


def assert_error_response(response, status_code, code):
    assert response.status_code == status_code, response.text

    result = response.json()

    assert set(result) == {"code", "message"}
    assert result["code"] == code
    assert isinstance(result["message"], str)
    assert result["message"].strip()


def test_unauthorized_error(client):
    response = client.get("/rooms")

    assert_error_response(
        response,
        401,
        "UNAUTHORIZED",
    )

    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_forbidden_error(authorized_client):
    response = authorized_client.post(
        "/branches",
        json={
            "name": "Тестовый филиал",
            "address": "Москва",
            "time_zone": "Europe/Moscow",
        },
    )

    assert_error_response(
        response,
        403,
        "FORBIDDEN",
    )


def test_unknown_endpoint(client):
    response = client.get("/unknown-endpoint")

    assert_error_response(
        response,
        404,
        "NOT_FOUND",
    )


def test_method_not_allowed(client):
    response = client.post("/health")

    assert_error_response(
        response,
        405,
        "METHOD_NOT_ALLOWED",
    )

    assert "GET" in response.headers["allow"]


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"limit": "abc"},
        {"order": "invalid"},
    ],
)
def test_query_validation_error(
    authorized_client,
    params,
):
    response = authorized_client.get(
        "/rooms",
        params=params,
    )

    assert_error_response(
        response,
        422,
        "VALIDATION_ERROR",
    )


def test_path_validation_error(authorized_client):
    response = authorized_client.get("/rooms/-1")

    assert_error_response(
        response,
        422,
        "VALIDATION_ERROR",
    )


def test_missing_required_fields(admin_client):
    response = admin_client.post(
        "/branches",
        json={},
    )

    assert_error_response(
        response,
        422,
        "VALIDATION_ERROR",
    )


def test_invalid_json(admin_client):
    response = admin_client.post(
        "/branches",
        content='{"name":',
        headers={"Content-Type": "application/json"},
    )

    assert_error_response(
        response,
        422,
        "VALIDATION_ERROR",
    )


def test_validation_error_does_not_expose_input(
    authorized_client,
):
    secret = "private-test-value"

    response = authorized_client.get(
        "/rooms",
        params={"limit": secret},
    )

    assert_error_response(
        response,
        422,
        "VALIDATION_ERROR",
    )

    assert secret not in response.text


def test_database_unavailable(client, monkeypatch):
    def unavailable_connection():
        raise psycopg.OperationalError(
            "Connection failed: private-test-password"
        )

    monkeypatch.setattr(
        main,
        "get_connection",
        unavailable_connection,
    )

    response = client.get("/health/db")

    assert_error_response(
        response,
        503,
        "DATABASE_UNAVAILABLE",
    )

    assert "private-test-password" not in response.text


def test_unknown_database_error(client, monkeypatch):
    def broken_connection():
        raise psycopg.ProgrammingError(
            "SELECT private_column FROM users"
        )

    monkeypatch.setattr(
        main,
        "get_connection",
        broken_connection,
    )

    response = client.get("/health/db")

    assert_error_response(
        response,
        500,
        "DATABASE_ERROR",
    )

    assert "SELECT" not in response.text
    assert "private_column" not in response.text


def test_unexpected_error(monkeypatch):
    monkeypatch.setenv(
        "POSTGRES_DB",
        "coworking_test",
    )

    def broken_connection():
        raise RuntimeError(
            "Internal private information"
        )

    monkeypatch.setattr(
        main,
        "get_connection",
        broken_connection,
    )

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as test_client:
        response = test_client.get("/health/db")

    assert_error_response(
        response,
        500,
        "INTERNAL_ERROR",
    )

    assert "Internal private information" not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text


def test_openapi_error_schema(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200

    schema = response.json()

    assert "ErrorResponse" in schema["components"]["schemas"]

    error_schema = schema["components"]["schemas"]["ErrorResponse"]

    assert "code" in error_schema["properties"]
    assert "message" in error_schema["properties"]


@pytest.mark.parametrize(
    "status_code",
    ["401", "403", "422", "500", "503"],
)
def test_rooms_openapi_errors(client, status_code):
    schema = client.get("/openapi.json").json()

    responses = schema["paths"]["/rooms"]["get"]["responses"]

    assert status_code in responses

    error_schema = responses[status_code]["content"][
        "application/json"
    ]["schema"]

    assert error_schema["$ref"] == (
        "#/components/schemas/ErrorResponse"
    )