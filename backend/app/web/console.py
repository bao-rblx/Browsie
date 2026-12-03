"""Server-rendered Jinja2 back-office console (/admin/*)."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus

from fastapi import APIRouter, Cookie, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import db
from ..api.admin import clear_session_cookies, current_user, set_session_cookies
from ..config import settings
from ..domain.cache import TTL_SECONDS
from ..domain.exceptions import AppError, ForbiddenError
from ..domain.models import AdminUser, SourceType
from ..domain.security import verify_csrf
from ..services.admin_service import AdminService
from ..services.auth_service import AuthService
from ..state import get_admin_service, get_auth_service

router = APIRouter(prefix="/admin")

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _fmt_time(ts: Optional[float]) -> str:
    if not ts:
        return "Never"
    return datetime.fromtimestamp(ts).strftime("%d %b %Y, %H:%M")


def _ago(ts: Optional[float]) -> str:
    if not ts:
        return "Never"
    diff = max(0, int(time.time() - ts))
    if diff < 60:
        return f"{diff}s ago"
    if diff < 3600:
        return f"{diff // 60}m ago"
    if diff < 86400:
        return f"{diff // 3600}h ago"
    return f"{diff // 86400}d ago"


templates.env.filters["fmt_time"] = _fmt_time
templates.env.filters["ago"] = _ago


def _redirect(path: str, *, flash: str = "", kind: str = "ok") -> RedirectResponse:
    url = path
    if flash:
        url += f"{'&' if '?' in path else '?'}flash={quote_plus(flash)}&kind={quote_plus(kind)}"
    return RedirectResponse(url=url, status_code=303)


def _ctx(
    request: Request,
    user: AdminUser,
    *,
    active_nav: str,
    csrf_token: str = "",
    flash: str = "",
    kind: str = "ok",
    **extra,
) -> dict:
    return {
        "request": request,
        "user": user,
        "active_nav": active_nav,
        "csrf_token": csrf_token,
        "flash": flash or request.query_params.get("flash", ""),
        "flash_kind": kind if flash else request.query_params.get("kind", "ok"),
        "ruleset_version": db.get_ruleset_version(),
        "open_feedback_count": db.count_open_feedback(),
        **extra,
    }


def _check_form_csrf(cookie_token: str, form_token: str) -> None:
    if not verify_csrf(cookie_token, form_token):
        raise ForbiddenError("Invalid or missing CSRF token")


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


# ---------------- auth routes ----------------

@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, user: Optional[AdminUser] = Depends(current_user)):
    if user is not None:
        return _redirect("/admin")
    return templates.TemplateResponse(
        request,
        "login.html",
        {"error": request.query_params.get("error", ""), "ruleset_version": db.get_ruleset_version()},
    )


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(default=""),
    password: str = Form(default=""),
    auth: AuthService = Depends(get_auth_service),
):
    try:
        _, raw_token = auth.login(username, password, ip=_ip(request))
    except AppError as exc:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": exc.message, "username": username, "ruleset_version": db.get_ruleset_version()},
            status_code=exc.status_code,
        )
    resp = _redirect("/admin")
    set_session_cookies(resp, raw_token)
    return resp


@router.post("/logout")
def logout_submit(
    request: Request,
    browsie_session: str = Cookie(default=""),
    browsie_csrf: str = Cookie(default=""),
    csrf_token: str = Form(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    auth: AuthService = Depends(get_auth_service),
):
    if user is None:
        return _redirect("/admin/login")
    _check_form_csrf(browsie_csrf, csrf_token)
    auth.logout(browsie_session, actor=user.username, ip=_ip(request))
    resp = _redirect("/admin/login")
    clear_session_cookies(resp)
    return resp


# ---------------- dashboard (UC9) ----------------

@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
def overview_page(
    request: Request,
    window: str = "30d",
    browsie_csrf: str = Cookie(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    stats = admin.get_stats(user, window=window)
    recent = admin.list_detections(user)[:12]
    open_fb = admin.list_feedback(user, status="OPEN")[:6]
    return templates.TemplateResponse(
        request,
        "overview.html",
        _ctx(
            request,
            user,
            active_nav="overview",
            csrf_token=browsie_csrf,
            stats=stats,
            recent=recent,
            open_fb=open_fb,
            generated_at=_fmt_time(time.time()),
        ),
    )


# ---------------- rules (UC8, BR-09) ----------------

@router.get("/rules", response_class=HTMLResponse)
def rules_page(
    request: Request,
    edit: str = "",
    browsie_csrf: str = Cookie(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    rules = admin.list_rules(user)
    grouped = {
        "GAMBLING": [r for r in rules if r["category"] == "GAMBLING"],
        "SPAM": [r for r in rules if r["category"] == "SPAM"],
        "FAKE_NEWS": [r for r in rules if r["category"] == "FAKE_NEWS"],
    }
    editing = next((r for r in rules if r["id"] == edit), None) if edit else None
    return templates.TemplateResponse(
        request,
        "rules.html",
        _ctx(
            request,
            user,
            active_nav="rules",
            csrf_token=browsie_csrf,
            grouped=grouped,
            total_rules=len(rules),
            editing=editing,
        ),
    )


@router.post("/rules")
def rules_save(
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    csrf_token: str = Form(default=""),
    rule_id: str = Form(default=""),
    pattern: str = Form(default=""),
    weight: str = Form(default="0.5"),
    category: str = Form(default="SPAM"),
    description: str = Form(default=""),
    enabled: Optional[str] = Form(default=None),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    _check_form_csrf(browsie_csrf, csrf_token)
    try:
        version, created = admin.save_rule(
            user,
            rule_id=rule_id,
            pattern=pattern,
            weight=weight,  # type: ignore[arg-type]
            category=category,
            enabled=enabled is not None,
            description=description,
            ip=_ip(request),
        )
        msg = f"Rule {rule_id.strip()} {'published' if created else 'updated'} (ruleset {version})."
        return _redirect("/admin/rules", flash=msg, kind="ok")
    except AppError as exc:
        if exc.status_code == 403:
            raise
        return _redirect("/admin/rules", flash=exc.message, kind="err")


@router.post("/rules/{rule_id}/toggle")
def rules_toggle(
    rule_id: str,
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    csrf_token: str = Form(default=""),
    enabled: str = Form(default="false"),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    _check_form_csrf(browsie_csrf, csrf_token)
    want = enabled.lower() == "true"
    version = admin.toggle_rule(user, rule_id, want, ip=_ip(request))
    return _redirect("/admin/rules", flash=f"Rule {rule_id} {'enabled' if want else 'disabled'} (ruleset {version}).")


@router.post("/rules/{rule_id}/delete")
def rules_delete(
    rule_id: str,
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    csrf_token: str = Form(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    _check_form_csrf(browsie_csrf, csrf_token)
    version = admin.delete_rule(user, rule_id, ip=_ip(request))
    return _redirect("/admin/rules", flash=f"Rule {rule_id} deleted (ruleset {version}).")


# ---------------- allowlist (UC10, BR-12) ----------------

@router.get("/allowlist", response_class=HTMLResponse)
def allowlist_page(
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    entries = admin.list_allowlist(user)
    return templates.TemplateResponse(
        request,
        "allowlist.html",
        _ctx(request, user, active_nav="allowlist", csrf_token=browsie_csrf, entries=entries),
    )


@router.post("/allowlist")
def allowlist_add(
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    csrf_token: str = Form(default=""),
    domain: str = Form(default=""),
    reason: str = Form(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    _check_form_csrf(browsie_csrf, csrf_token)
    try:
        row = admin.add_allowlist(user, domain, reason, ip=_ip(request))
        return _redirect("/admin/allowlist", flash=f"Added {row['domain']} to global allowlist.")
    except AppError as exc:
        if exc.status_code == 403:
            raise
        return _redirect("/admin/allowlist", flash=exc.message, kind="err")


@router.post("/allowlist/{entry_id}/remove")
def allowlist_remove(
    entry_id: int,
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    csrf_token: str = Form(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    _check_form_csrf(browsie_csrf, csrf_token)
    domain = admin.remove_allowlist(user, entry_id, ip=_ip(request))
    return _redirect("/admin/allowlist", flash=f"Removed {domain} from global allowlist.")


# ---------------- feedback (UC11, BR-11) ----------------

@router.get("/feedback", response_class=HTMLResponse)
def feedback_page(
    request: Request,
    status: str = "OPEN",
    browsie_csrf: str = Cookie(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    items = admin.list_feedback(user, status=status)
    return templates.TemplateResponse(
        request,
        "feedback.html",
        _ctx(request, user, active_nav="feedback", csrf_token=browsie_csrf, items=items, status_filter=status),
    )


@router.post("/feedback/{feedback_id}/review")
def feedback_review(
    feedback_id: int,
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    csrf_token: str = Form(default=""),
    status: str = Form(default="REVIEWED"),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    _check_form_csrf(browsie_csrf, csrf_token)
    fb = admin.review_feedback(user, feedback_id, status, ip=_ip(request))
    return _redirect("/admin/feedback", flash=f"Correction #{fb.id} marked {fb.status.value.lower()}.")


# ---------------- detections (UC11) ----------------

@router.get("/detections", response_class=HTMLResponse)
def detections_page(
    request: Request,
    label: str = "ALL",
    browsie_csrf: str = Cookie(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    rows = admin.list_detections(user, label=label)
    return templates.TemplateResponse(
        request,
        "detections.html",
        _ctx(request, user, active_nav="detections", csrf_token=browsie_csrf, detections=rows, label_filter=label),
    )


# ---------------- accounts (UC10, BR-10) ----------------

@router.get("/accounts", response_class=HTMLResponse)
def accounts_page(
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    accounts = admin.list_accounts(user)
    return templates.TemplateResponse(
        request,
        "accounts.html",
        _ctx(request, user, active_nav="accounts", csrf_token=browsie_csrf, accounts=accounts),
    )


@router.post("/accounts")
def accounts_create(
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    csrf_token: str = Form(default=""),
    username: str = Form(default=""),
    display_name: str = Form(default=""),
    password: str = Form(default=""),
    role: str = Form(default="ANALYST"),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    _check_form_csrf(browsie_csrf, csrf_token)
    try:
        created = admin.create_account(
            user,
            username=username,
            display_name=display_name,
            password=password,
            role=role,
            ip=_ip(request),
        )
        return _redirect("/admin/accounts", flash=f"Created account {created.username} ({created.role.value}).")
    except AppError as exc:
        if exc.status_code == 403:
            raise
        return _redirect("/admin/accounts", flash=exc.message, kind="err")


@router.post("/accounts/{user_id}/update")
def accounts_update(
    user_id: int,
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    csrf_token: str = Form(default=""),
    display_name: str = Form(default=""),
    role: str = Form(default=""),
    password: str = Form(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    _check_form_csrf(browsie_csrf, csrf_token)
    try:
        updated = admin.update_account(
            user,
            user_id,
            display_name=display_name,
            role=role or None,
            new_password=password or None,
            ip=_ip(request),
        )
        return _redirect("/admin/accounts", flash=f"Updated account {updated.username}.")
    except AppError as exc:
        if exc.status_code == 403:
            raise
        return _redirect("/admin/accounts", flash=exc.message, kind="err")


@router.post("/accounts/{user_id}/toggle")
def accounts_toggle(
    user_id: int,
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    csrf_token: str = Form(default=""),
    active: str = Form(default="false"),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    _check_form_csrf(browsie_csrf, csrf_token)
    try:
        updated = admin.update_account(user, user_id, active=(active.lower() == "true"), ip=_ip(request))
        return _redirect(
            "/admin/accounts",
            flash=f"Account {updated.username} {'enabled' if updated.active else 'disabled'}.",
        )
    except AppError as exc:
        if exc.status_code == 403:
            raise
        return _redirect("/admin/accounts", flash=exc.message, kind="err")


# ---------------- audit & system ----------------

@router.get("/audit", response_class=HTMLResponse)
def audit_page(
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    events = admin.list_audit(user)
    return templates.TemplateResponse(
        request,
        "audit.html",
        _ctx(request, user, active_nav="audit", csrf_token=browsie_csrf, events=events),
    )


@router.get("/system", response_class=HTMLResponse)
def system_page(
    request: Request,
    browsie_csrf: str = Cookie(default=""),
    user: Optional[AdminUser] = Depends(current_user),
    admin: AdminService = Depends(get_admin_service),
):
    if user is None:
        return _redirect("/admin/login")
    eng = admin.detection.engine
    db_health = db.check_db_health()
    safe_db = settings.database_url.split("@")[-1] if "@" in settings.database_url else settings.database_url
    return templates.TemplateResponse(
        request,
        "system.html",
        _ctx(
            request,
            user,
            active_nav="system",
            csrf_token=browsie_csrf,
            db_health=db_health,
            model_name=getattr(eng.llm, "model", "unknown"),
            active_rules=len(eng.ruleset.rules),
            cache_size=len(eng.cache),
            text_ttl_min=TTL_SECONDS[SourceType.TEXT] // 60,
            image_ttl_min=TTL_SECONDS[SourceType.IMAGE] // 60,
            safe_db=safe_db,
            cfg=settings,
            api_token_required=bool(settings.api_token),
        ),
    )
