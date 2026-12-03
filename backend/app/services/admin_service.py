"""Administrative use cases: rules (BR-09), global allowlist (BR-12), accounts,
feedback review (BR-11), statistics and audit trail.
"""
from __future__ import annotations

import re
from typing import Optional

from .. import db
from ..domain.exceptions import ConflictError, NotFoundError, ValidationError
from ..domain.models import AdminUser, AllowlistEntry, FeedbackStatus, Role, RuleCategory
from ..domain.security import hash_password, validate_password, validate_username
from .auth_service import AuthService
from .detection_service import DetectionService

RULE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
MAX_PATTERN_LEN = 500
MAX_DESCRIPTION_LEN = 255
WINDOW_HOURS = {"6h": 6, "24h": 24, "7d": 24 * 7, "30d": 24 * 30}


def validate_rule(
    rule_id: str,
    pattern: str,
    weight: float,
    category: str,
    description: str = "",
) -> tuple[str, str, float, RuleCategory, str]:
    """BR-09: an invalid rule is rejected as a whole; nothing partially applied."""
    rule_id = (rule_id or "").strip()
    if not RULE_ID_RE.match(rule_id):
        raise ValidationError(
            "Rule id must start with a letter or digit and use only a-z, 0-9, dot, dash or underscore (2-64 chars).",
            field="id",
        )
    pattern = (pattern or "").strip()
    if not pattern:
        raise ValidationError("Pattern must not be empty", field="pattern")
    if len(pattern) > MAX_PATTERN_LEN:
        raise ValidationError(f"Pattern must be at most {MAX_PATTERN_LEN} characters", field="pattern")
    try:
        re.compile(pattern, re.IGNORECASE | re.UNICODE)
    except re.error as exc:
        raise ValidationError(f"Pattern is not a valid regular expression: {exc}", field="pattern") from exc
    try:
        weight = float(weight)
    except (TypeError, ValueError) as exc:
        raise ValidationError("Weight must be a number between 0 and 1", field="weight") from exc
    if not 0.0 <= weight <= 1.0:
        raise ValidationError("Weight must be between 0 and 1", field="weight")
    try:
        cat = RuleCategory(str(category).upper())
    except ValueError as exc:
        raise ValidationError("Category must be SPAM, FAKE_NEWS or GAMBLING", field="category") from exc
    desc = (description or "").strip()
    if len(desc) > MAX_DESCRIPTION_LEN:
        raise ValidationError(f"Description must be at most {MAX_DESCRIPTION_LEN} characters", field="description")
    return rule_id, pattern, weight, cat, desc


class AdminService:
    def __init__(self, detection_service: DetectionService) -> None:
        self.detection = detection_service

    # -------- rules (UC8, BR-09) --------

    def list_rules(self, actor: Optional[AdminUser]) -> list[dict]:
        AuthService.require_reader(actor)
        return db.list_rule_rows()

    def save_rule(
        self,
        actor: Optional[AdminUser],
        *,
        rule_id: str,
        pattern: str,
        weight: float,
        category: str,
        enabled: bool = True,
        description: str = "",
        ip: str = "",
    ) -> tuple[str, bool]:
        admin = AuthService.require_admin(actor)
        rid, pat, w, cat, desc = validate_rule(rule_id, pattern, weight, category, description)
        version, created = db.upsert_rule(
            rid,
            pat,
            w,
            cat,
            enabled=bool(enabled),
            description=desc,
            actor=admin.username,
            ip=ip,
        )
        self.detection.reload_rules()
        return version, created

    def toggle_rule(self, actor: Optional[AdminUser], rule_id: str, enabled: bool, *, ip: str = "") -> str:
        admin = AuthService.require_admin(actor)
        version = db.set_rule_enabled(rule_id, enabled, actor=admin.username, ip=ip)
        if version is None:
            raise NotFoundError(f"Rule {rule_id!r} not found", field="id")
        self.detection.reload_rules()
        return version

    def delete_rule(self, actor: Optional[AdminUser], rule_id: str, *, ip: str = "") -> str:
        admin = AuthService.require_admin(actor)
        version = db.delete_rule(rule_id, actor=admin.username, ip=ip)
        if version is None:
            raise NotFoundError(f"Rule {rule_id!r} not found", field="id")
        self.detection.reload_rules()
        return version

    # -------- global allowlist (UC10, BR-12) --------

    def list_allowlist(self, actor: Optional[AdminUser]) -> list[dict]:
        AuthService.require_reader(actor)
        return db.list_allowlist()

    def add_allowlist(
        self,
        actor: Optional[AdminUser],
        domain: str,
        reason: str = "",
        *,
        ip: str = "",
    ) -> dict:
        admin = AuthService.require_admin(actor)
        try:
            entry = AllowlistEntry(domain, reason=(reason or "").strip()[:255])
        except ValueError as exc:
            raise ValidationError("Enter a valid domain such as example.com or *.example.com", field="domain") from exc
        row = db.add_allowlist_entry(entry.domain, entry.reason, actor=admin.username, ip=ip)
        if row is None:
            raise ConflictError(f"Domain {entry.domain} is already on the global allowlist", field="domain")
        return row

    def remove_allowlist(self, actor: Optional[AdminUser], entry_id: int, *, ip: str = "") -> str:
        admin = AuthService.require_admin(actor)
        domain = db.remove_allowlist_entry(entry_id, actor=admin.username, ip=ip)
        if domain is None:
            raise NotFoundError("Allowlist entry not found", field="id")
        return domain

    # -------- accounts (UC10, BR-10) --------

    def list_accounts(self, actor: Optional[AdminUser]) -> list[AdminUser]:
        AuthService.require_reader(actor)
        return db.list_users()

    def create_account(
        self,
        actor: Optional[AdminUser],
        *,
        username: str,
        display_name: str,
        password: str,
        role: str,
        ip: str = "",
    ) -> AdminUser:
        admin = AuthService.require_admin(actor)
        clean_user = validate_username(username)
        clean_pass = validate_password(password)
        disp = (display_name or "").strip()[:64] or clean_user
        try:
            role_enum = Role(str(role).upper())
        except ValueError as exc:
            raise ValidationError("Role must be ADMIN or ANALYST", field="role") from exc
        created = db.create_user(clean_user, disp, hash_password(clean_pass), role_enum, actor=admin.username, ip=ip)
        if created is None:
            raise ConflictError(f"Username {clean_user!r} already exists", field="username")
        return created

    def update_account(
        self,
        actor: Optional[AdminUser],
        user_id: int,
        *,
        display_name: Optional[str] = None,
        role: Optional[str] = None,
        active: Optional[bool] = None,
        new_password: Optional[str] = None,
        ip: str = "",
    ) -> AdminUser:
        admin = AuthService.require_admin(actor)
        target = db.get_user_by_id(user_id)
        if target is None:
            raise NotFoundError("Account not found", field="userId")

        role_enum: Optional[Role] = None
        if role is not None:
            try:
                role_enum = Role(str(role).upper())
            except ValueError as exc:
                raise ValidationError("Role must be ADMIN or ANALYST", field="role") from exc
            if target.id == admin.id and role_enum != Role.ADMIN:
                raise ValidationError("You cannot demote your own administrator account.", field="role")

        if active is not None and target.id == admin.id and not active:
            raise ValidationError("You cannot disable your own active administrator account.", field="active")

        pw_hash: Optional[str] = None
        if new_password is not None and new_password != "":
            pw_hash = hash_password(validate_password(new_password))

        disp = display_name.strip()[:64] if display_name is not None and display_name.strip() else None
        updated = db.update_user_account(
            user_id,
            display_name=disp,
            role=role_enum,
            active=active,
            password_hash=pw_hash,
            actor=admin.username,
            ip=ip,
        )
        assert updated is not None
        return updated

    # -------- feedback, stats, detections, audit (UC9, UC11) --------

    def list_feedback(self, actor: Optional[AdminUser], status: Optional[str] = None):
        AuthService.require_reader(actor)
        return db.list_feedback(status=status)

    def review_feedback(self, actor: Optional[AdminUser], feedback_id: int, status: str, *, ip: str = ""):
        admin = AuthService.require_admin(actor)
        try:
            st = FeedbackStatus(str(status).upper())
        except ValueError as exc:
            raise ValidationError("Status must be REVIEWED or DISMISSED", field="status") from exc
        if st == FeedbackStatus.OPEN:
            raise ValidationError("Cannot reopen closed feedback via review", field="status")
        updated = db.update_feedback_status(feedback_id, st, actor=admin.username, ip=ip)
        if updated is None:
            raise NotFoundError("Feedback entry not found", field="feedbackId")
        return updated

    def get_stats(self, actor: Optional[AdminUser], window: str = "30d") -> dict:
        AuthService.require_reader(actor)
        hours = WINDOW_HOURS.get(window, 24 * 30)
        stats = db.compute_stats(window_hours=hours)
        stats["window"] = window if window in WINDOW_HOURS else "30d"
        stats["rulesetVersion"] = self.detection.engine.ruleset.version
        stats["model"] = getattr(self.detection.engine.llm, "model", "unknown")
        return stats

    def list_detections(self, actor: Optional[AdminUser], label: Optional[str] = None):
        AuthService.require_reader(actor)
        return db.list_detections(label=label)

    def list_audit(self, actor: Optional[AdminUser]):
        AuthService.require_reader(actor)
        return db.list_audit()
