"""Jinja2 back-office console route and form tests (13 tests)."""
import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.services.admin_service import AdminService
from app.state import get_admin_service, get_detection_service


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def _sign_in(client: TestClient, username: str = "admin", password: str = "ChangeMe123!") -> str:
    r = client.post("/admin/login", data={"username": username, "password": password}, follow_redirects=False)
    assert r.status_code == 303
    return client.cookies.get("browsie_csrf", "")


def test_anonymous_console_redirects_to_login(client):
    client.cookies.clear()
    r = client.get("/admin", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/login"


def test_login_page_renders(client):
    r = client.get("/admin/login")
    assert r.status_code == 200 and "Sign in" in r.text


@pytest.mark.parametrize(
    "path",
    [
        "/admin",
        "/admin/rules",
        "/admin/allowlist",
        "/admin/feedback",
        "/admin/detections",
        "/admin/accounts",
        "/admin/audit",
        "/admin/system",
    ],
)
def test_all_eight_console_pages_render(client, path):
    _sign_in(client)
    r = client.get(path)
    assert r.status_code == 200


def test_console_rule_create_and_delete_flow(client):
    csrf = _sign_in(client)
    r = client.post(
        "/admin/rules",
        data={
            "csrf_token": csrf,
            "rule_id": "s-console-rule",
            "pattern": r"\bbonus\s+code\b",
            "weight": "0.45",
            "category": "SPAM",
            "description": "Console form rule",
            "enabled": "on",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "published" in r.headers["location"]

    d = client.post(
        "/admin/rules/s-console-rule/delete",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert d.status_code == 303


def test_console_allowlist_and_feedback_forms(client):
    csrf = _sign_in(client)
    a = client.post(
        "/admin/allowlist",
        data={"csrf_token": csrf, "domain": "console.example.org", "reason": "Trusted test"},
        follow_redirects=False,
    )
    assert a.status_code == 303
    entries = db.list_allowlist()
    entry = next(e for e in entries if e["domain"] == "console.example.org")
    rem = client.post(
        f"/admin/allowlist/{entry['id']}/remove",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert rem.status_code == 303

    _, v, _ = get_detection_service().analyze_text("Kiếm tiền online tại nhà, Zalo: 0901 234 567")
    fb = get_detection_service().submit_feedback(v.detection_id, "BENIGN", "Console review")
    rv = client.post(
        f"/admin/feedback/{fb.id}/review",
        data={"csrf_token": csrf, "status": "DISMISSED"},
        follow_redirects=False,
    )
    assert rv.status_code == 303


def test_console_analyst_can_read_but_cannot_mutate(client):
    admin = db.get_user_by_username("admin")
    assert admin is not None
    if db.get_user_by_username("console_analyst") is None:
        svc: AdminService = get_admin_service()
        svc.create_account(
            admin,
            username="console_analyst",
            display_name="Console Analyst",
            password="AnalystPass123",
            role="ANALYST",
        )
    csrf = _sign_in(client, "console_analyst", "AnalystPass123")
    assert client.get("/admin/rules").status_code == 200
    w = client.post(
        "/admin/allowlist",
        data={"csrf_token": csrf, "domain": "blocked.example.net", "reason": "Should fail"},
        follow_redirects=False,
    )
    assert w.status_code == 403
