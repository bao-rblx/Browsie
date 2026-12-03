"""Admin JSON API with session cookies, double-submit CSRF and RBAC (BR-10)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Header, Request, Response
from pydantic import BaseModel, Field

from ..config import settings
from ..domain.exceptions import AuthError, ForbiddenError
from ..domain.models import AdminUser
from ..domain.security import generate_token, verify_csrf
from ..services.admin_service import AdminService
from ..services.auth_service import AuthService
from ..state import get_admin_service, get_auth_service

router = APIRouter(prefix="/admin/api")

SESSION_COOKIE = "browsie_session"
CSRF_COOKIE = "browsie_csrf"


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def current_user(
    browsie_session: str = Cookie(default=""),
    auth: AuthService = Depends(get_auth_service),
) -> Optional[AdminUser]:
    return auth.authenticate_session(browsie_session)


def require_reader(user: Optional[AdminUser] = Depends(current_user)) -> AdminUser:
    return AuthService.require_reader(user)


def require_admin_csrf(
    user: Optional[AdminUser] = Depends(current_user),
    browsie_csrf: str = Cookie(default=""),
    x_csrf_token: str = Header(default=""),
) -> AdminUser:
    admin = AuthService.require_admin(user)
    if not verify_csrf(browsie_csrf, x_csrf_token):
        raise ForbiddenError("Invalid or missing CSRF token")
    return admin


def set_session_cookies(response: Response, raw_token: str) -> str:
    csrf_token = generate_token()
    response.set_cookie(
        SESSION_COOKIE,
        raw_token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.session_ttl_seconds,
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.session_ttl_seconds,
        path="/",
    )
    return csrf_token


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


# ---------------- schemas ----------------

class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class RuleIn(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    pattern: str = Field(min_length=1, max_length=500)
    weight: float
    category: str
    enabled: bool = True
    description: str = Field(default="", max_length=255)


class AllowlistIn(BaseModel):
    domain: str = Field(min_length=1, max_length=253)
    reason: str = Field(default="", max_length=255)


class UserCreateIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    displayName: str = Field(default="", max_length=64)
    password: str = Field(min_length=1, max_length=128)
    role: str = "ANALYST"


class UserPatchIn(BaseModel):
    displayName: Optional[str] = Field(default=None, max_length=64)
    role: Optional[str] = None
    active: Optional[bool] = None
    password: Optional[str] = Field(default=None, max_length=128)


class FeedbackReviewIn(BaseModel):
    status: str


# ---------------- routes ----------------

@router.post("/login")
def api_login(
    body: LoginIn,
    request: Request,
    response: Response,
    auth: AuthService = Depends(get_auth_service),
):
    user, raw_token = auth.login(body.username, body.password, ip=_client_ip(request))
    csrf = set_session_cookies(response, raw_token)
    return {"user": user.to_dict(), "csrfToken": csrf}


@router.post("/logout")
def api_logout(
    request: Request,
    response: Response,
    browsie_session: str = Cookie(default=""),
    browsie_csrf: str = Cookie(default=""),
    x_csrf_token: str = Header(default=""),
    auth: AuthService = Depends(get_auth_service),
):
    user = auth.authenticate_session(browsie_session)
    if user is None:
        raise AuthError("Authentication required")
    if not verify_csrf(browsie_csrf, x_csrf_token):
        raise ForbiddenError("Invalid or missing CSRF token")
    auth.logout(browsie_session, actor=user.username, ip=_client_ip(request))
    clear_session_cookies(response)
    return {"ok": True}


@router.get("/stats")
def api_stats(
    window: str = "30d",
    user: AdminUser = Depends(require_reader),
    admin: AdminService = Depends(get_admin_service),
):
    return admin.get_stats(user, window=window)


@router.get("/rules")
def api_list_rules(
    user: AdminUser = Depends(require_reader),
    admin: AdminService = Depends(get_admin_service),
):
    return {"rulesetVersion": admin.detection.engine.ruleset.version, "rules": admin.list_rules(user)}


@router.post("/rules")
def api_save_rule(
    body: RuleIn,
    request: Request,
    user: AdminUser = Depends(require_admin_csrf),
    admin: AdminService = Depends(get_admin_service),
):
    version, created = admin.save_rule(
        user,
        rule_id=body.id,
        pattern=body.pattern,
        weight=body.weight,
        category=body.category,
        enabled=body.enabled,
        description=body.description,
        ip=_client_ip(request),
    )
    return {"rulesetVersion": version, "created": created}


@router.delete("/rules/{rule_id}")
def api_delete_rule(
    rule_id: str,
    request: Request,
    user: AdminUser = Depends(require_admin_csrf),
    admin: AdminService = Depends(get_admin_service),
):
    version = admin.delete_rule(user, rule_id, ip=_client_ip(request))
    return {"rulesetVersion": version}


@router.get("/allowlist")
def api_list_allowlist(
    user: AdminUser = Depends(require_reader),
    admin: AdminService = Depends(get_admin_service),
):
    return {"entries": admin.list_allowlist(user)}


@router.post("/allowlist")
def api_add_allowlist(
    body: AllowlistIn,
    request: Request,
    user: AdminUser = Depends(require_admin_csrf),
    admin: AdminService = Depends(get_admin_service),
):
    return admin.add_allowlist(user, body.domain, body.reason, ip=_client_ip(request))


@router.delete("/allowlist/{entry_id}")
def api_remove_allowlist(
    entry_id: int,
    request: Request,
    user: AdminUser = Depends(require_admin_csrf),
    admin: AdminService = Depends(get_admin_service),
):
    domain = admin.remove_allowlist(user, entry_id, ip=_client_ip(request))
    return {"removed": domain}


@router.get("/users")
def api_list_users(
    user: AdminUser = Depends(require_reader),
    admin: AdminService = Depends(get_admin_service),
):
    return {"users": [u.to_dict() for u in admin.list_accounts(user)]}


@router.post("/users")
def api_create_user(
    body: UserCreateIn,
    request: Request,
    user: AdminUser = Depends(require_admin_csrf),
    admin: AdminService = Depends(get_admin_service),
):
    created = admin.create_account(
        user,
        username=body.username,
        display_name=body.displayName,
        password=body.password,
        role=body.role,
        ip=_client_ip(request),
    )
    return created.to_dict()


@router.patch("/users/{user_id}")
def api_update_user(
    user_id: int,
    body: UserPatchIn,
    request: Request,
    user: AdminUser = Depends(require_admin_csrf),
    admin: AdminService = Depends(get_admin_service),
):
    updated = admin.update_account(
        user,
        user_id,
        display_name=body.displayName,
        role=body.role,
        active=body.active,
        new_password=body.password,
        ip=_client_ip(request),
    )
    return updated.to_dict()


@router.get("/feedback")
def api_list_feedback(
    status: Optional[str] = None,
    user: AdminUser = Depends(require_reader),
    admin: AdminService = Depends(get_admin_service),
):
    return {"feedback": [f.to_dict() for f in admin.list_feedback(user, status=status)]}


@router.post("/feedback/{feedback_id}")
def api_review_feedback(
    feedback_id: int,
    body: FeedbackReviewIn,
    request: Request,
    user: AdminUser = Depends(require_admin_csrf),
    admin: AdminService = Depends(get_admin_service),
):
    return admin.review_feedback(user, feedback_id, body.status, ip=_client_ip(request)).to_dict()


@router.get("/detections")
def api_list_detections(
    label: Optional[str] = None,
    user: AdminUser = Depends(require_reader),
    admin: AdminService = Depends(get_admin_service),
):
    return {"detections": [d.to_dict() for d in admin.list_detections(user, label=label)]}


@router.get("/audit")
def api_list_audit(
    user: AdminUser = Depends(require_reader),
    admin: AdminService = Depends(get_admin_service),
):
    return {"events": [e.to_dict() for e in admin.list_audit(user)]}
