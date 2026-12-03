"""AdminService tests: BR-09 rule versioning, BR-10 safety guards, BR-12 allowlist & stats (8 tests)."""
import pytest
from fastapi.testclient import TestClient

from app import db
from app.domain.exceptions import ConflictError, ValidationError
from app.main import app
from app.state import get_admin_service, get_detection_service


@pytest.fixture(scope="module")
def ready_app():
    with TestClient(app) as c:
        yield c


def _admin_user():
    u = db.get_user_by_username("admin")
    assert u is not None
    return u


def _analyst_user():
    admin = _admin_user()
    svc = get_admin_service()
    existing = db.get_user_by_username("svc_analyst")
    if existing:
        return existing
    return svc.create_account(
        admin,
        username="svc_analyst",
        display_name="Service Analyst",
        password="AnalystPass123",
        role="ANALYST",
    )


def test_br09_rule_create_bumps_version_and_audits(ready_app):
    svc = get_admin_service()
    admin = _admin_user()
    before = db.get_ruleset_version()
    ver, created = svc.save_rule(
        admin,
        rule_id="s-custom-test",
        pattern=r"\bfree\s+voucher\b",
        weight=0.5,
        category="SPAM",
        description="Test voucher rule",
    )
    assert created is True and ver != before
    events = svc.list_audit(admin)
    assert any(e.action == "rule.create" and e.target == "s-custom-test" for e in events)


def test_br09_invalid_regex_rejected_without_version_bump(ready_app):
    svc = get_admin_service()
    admin = _admin_user()
    before = db.get_ruleset_version()
    with pytest.raises(ValidationError) as exc:
        svc.save_rule(admin, rule_id="s-bad-rx", pattern="[unclosed", weight=0.5, category="SPAM")
    assert exc.value.field == "pattern"
    assert db.get_ruleset_version() == before


def test_br09_weight_out_of_range_rejected(ready_app):
    svc = get_admin_service()
    admin = _admin_user()
    with pytest.raises(ValidationError) as exc:
        svc.save_rule(admin, rule_id="s-bad-w", pattern="hello", weight=1.5, category="SPAM")
    assert exc.value.field == "weight"


def test_br09_rule_toggle_and_delete(ready_app):
    svc = get_admin_service()
    admin = _admin_user()
    svc.toggle_rule(admin, "s-custom-test", False)
    assert all(r.id != "s-custom-test" for r in get_detection_service().engine.ruleset.rules)
    svc.delete_rule(admin, "s-custom-test")
    assert all(r["id"] != "s-custom-test" for r in svc.list_rules(admin))


def test_br10_self_disable_and_self_demote_refused(ready_app):
    svc = get_admin_service()
    admin = _admin_user()
    with pytest.raises(ValidationError):
        svc.update_account(admin, admin.id, active=False)
    with pytest.raises(ValidationError):
        svc.update_account(admin, admin.id, role="ANALYST")


def test_br12_global_allowlist_precedes_local_and_prevents_duplicates(ready_app):
    svc = get_admin_service()
    admin = _admin_user()
    row = svc.add_allowlist(admin, "gov.vn", "Government domain")
    assert row["domain"] == "gov.vn"
    with pytest.raises(ConflictError):
        svc.add_allowlist(admin, "gov.vn", "Duplicate")
    _, verdict, _ = get_detection_service().analyze_text(
        "nhà cái fb88",
        url="https://sub.gov.vn/news",
        local_allowlist=[],
    )
    assert verdict.model_version == "allowlist"
    svc.remove_allowlist(admin, row["id"])


def test_feedback_review_workflow(ready_app):
    det = get_detection_service()
    svc = get_admin_service()
    admin = _admin_user()
    _, v, _ = det.analyze_text("Kiếm tiền online tại nhà, Zalo: 0901 234 567")
    assert v.detection_id is not None
    fb = det.submit_feedback(v.detection_id, "BENIGN", "False alarm check")
    reviewed = svc.review_feedback(admin, fb.id, "REVIEWED")
    assert reviewed.status.value == "REVIEWED"


def test_stats_window_and_analyst_read_access(ready_app):
    svc = get_admin_service()
    analyst = _analyst_user()
    stats = svc.get_stats(analyst, window="7d")
    assert stats["window"] == "7d" and stats["windowHours"] == 168
    assert isinstance(svc.list_detections(analyst), list)
