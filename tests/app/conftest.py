import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("POSTGRES_DB", "coworking_test")

    with TestClient(app) as test_client:
        yield test_client