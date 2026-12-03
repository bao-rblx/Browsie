"""Authentication, RBAC (BR-10), lockout (BR-13) and CSRF (D-03) tests (8 tests)."""
import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, username: str = "admin", password: str = "ChangeMe123!") -> str:
    r = client.post("/admin/api/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrfToken"]


def test_login_sets_session_and_csrf_cookies(client):
    r = client.post("/admin/api/login", json={"username": "admin", "password": "ChangeMe123!"})
    assert r.status_code == 200
    assert "browsie_session" in r.cookies and "browsie_csrf" in r.cookies


def test_wrong_password_returns_generic_401(client):
    r = client.post("/admin/api/login", json={"username": "admin", "password": "WrongPassword99"})
    assert r.status_code == 401
    assert "Invalid username or password" in r.json()["error"]["message"]


def test_br13_five_failures_lock_account(client):
    _login(client)  # reset first
    for _ in range(5):
        r = client.post("/admin/api/login", json={"username": "admin", "password": "WrongPassword99"})
        assert r.status_code == 401
    locked = client.post("/admin/api/login", json={"username": "admin", "password": "ChangeMe123!"})
    assert locked.status_code == 401
    assert "locked" in locked.json()["error"]["message"].lower()
    # Unlock directly for subsequent tests
    u = db.get_user_by_username("admin")
    assert u is not None
    db.update_user_lockout(u.id, 0, 0.0)


def test_br10_anonymous_admin_api_refused(client):
    client.cookies.clear()
    assert client.get("/admin/api/rules").status_code == 401
    assert client.post("/admin/api/rules", json={}).status_code == 401


def test_csrf_missing_rejected_on_json_write(client):
    _login(client)
    r = client.post(
        "/admin/api/allowlist",
        json={"domain": "csrf-test.example.com", "reason": "test"},
    )
    assert r.status_code == 403


def test_br10_analyst_is_read_only(client):
    csrf = _login(client)
    if db.get_user_by_username("analyst1") is None:
        r = client.post(
            "/admin/api/users",
            headers={"X-CSRF-Token": csrf},
            json={"username": "analyst1", "displayName": "Analyst", "password": "AnalystPass123", "role": "ANALYST"},
        )
        assert r.status_code == 200

    analyst_csrf = _login(client, "analyst1", "AnalystPass123")
    assert client.get("/admin/api/stats").status_code == 200
    assert client.get("/admin/api/audit").status_code == 200
    w = client.post(
        "/admin/api/allowlist",
        headers={"X-CSRF-Token": analyst_csrf},
        json={"domain": "blocked.example.com", "reason": "nope"},
    )
    assert w.status_code == 403


def test_logout_invalidates_session_replay(client):
    csrf = _login(client)
    saved_cookie = client.cookies.get("browsie_session")
    out = client.post("/admin/api/logout", headers={"X-CSRF-Token": csrf})
    assert out.status_code == 200
    client.cookies.set("browsie_session", saved_cookie)
    assert client.get("/admin/api/stats").status_code == 401


def test_expired_session_rejected(client):
    admin = db.get_user_by_username("admin")
    assert admin is not None
    db.create_session("deadbeef" * 8, admin.id, expires_at=1.0, ip="127.0.0.1")
    assert db.get_session_with_user("deadbeef" * 8, now=100.0) is None
