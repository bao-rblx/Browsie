"""Unit tests for database connection pooling and health endpoint verification (3 tests)."""
import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health_endpoint_structure(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] in ("ok", "degraded")
    assert "database" in data
    assert data["database"]["status"] == "connected"


def test_database_health_check_function():
    status = db.check_db_health()
    assert status["status"] == "connected"
    assert status["dialect"] in ("sqlite", "postgresql")
    assert "pool_size" in status


def test_config_endpoint_returns_rules(client):
    resp = client.get("/config")
    assert resp.status_code == 200
    data = resp.json()
    assert "rulesetVersion" in data
    assert "rules" in data and len(data["rules"]) > 0
    assert "sensitivity" in data
