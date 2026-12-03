"""Authentication, session management, per-IP login brake, lockout (BR-13) and RBAC (BR-10)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Callable, Optional

from .. import db
from ..config import settings
from ..domain.exceptions import AuthError, ForbiddenError
from ..domain.models import AdminUser
from ..domain.security import (
    LockoutState,
    generate_token,
    hash_token,
    is_locked,
    register_failure,
    register_success,
    verify_password,
)


class AuthService:
    def __init__(self, clock: Callable[[], float] = time.time, ip_limit_per_min: int = 20) -> None:
        self._clock = clock
        self._ip_limit = ip_limit_per_min
        self._ip_hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _check_ip_brake(self, ip: str) -> None:
        now = self._clock()
        key = ip or "unknown"
        with self._lock:
            q = self._ip_hits[key]
            while q and now - q[0] > 60.0:
                q.popleft()
            if len(q) >= self._ip_limit:
                raise AuthError("Too many sign-in attempts from this address. Please wait a minute.", code="rate_limited")
            q.append(now)

    def login(self, username: str, password: str, *, ip: str = "") -> tuple[AdminUser, str]:
        self._check_ip_brake(ip)
        now = self._clock()
        clean_user = (username or "").strip().lower()
        user = db.get_user_by_username(clean_user)
        if user is None or not user.active:
            raise AuthError("Invalid username or password")

        state = LockoutState(user.failed_attempts, user.locked_until)
        if is_locked(state, now):
            raise AuthError("Account temporarily locked due to failed sign-in attempts. Try again later.")

        if not verify_password(password or "", user.password_hash):
            nxt = register_failure(state, now)
            db.update_user_lockout(user.id, nxt.failed_attempts, nxt.locked_until)
            if is_locked(nxt, now):
                db.add_audit(user.username, "login.locked", user.username, "5 failed attempts", ip=ip)
            else:
                db.add_audit(user.username, "login.failed", user.username, f"attempt={nxt.failed_attempts}", ip=ip)
            raise AuthError("Invalid username or password")

        clean = register_success()
        db.update_user_lockout(user.id, clean.failed_attempts, clean.locked_until, last_login_at=now)
        raw_token = generate_token()
        db.create_session(hash_token(raw_token), user.id, now + settings.session_ttl_seconds, ip=ip)
        db.add_audit(user.username, "login.success", user.username, f"role={user.role.value}", ip=ip)
        user.failed_attempts = 0
        user.locked_until = 0.0
        user.last_login_at = now
        return user, raw_token

    def authenticate_session(self, raw_token: Optional[str]) -> Optional[AdminUser]:
        if not raw_token:
            return None
        return db.get_session_with_user(hash_token(raw_token), self._clock())

    def logout(self, raw_token: Optional[str], *, actor: str = "", ip: str = "") -> None:
        if raw_token:
            db.delete_session(hash_token(raw_token))
        if actor:
            db.add_audit(actor, "logout", actor, "", ip=ip)

    @staticmethod
    def require_reader(user: Optional[AdminUser]) -> AdminUser:
        if user is None or not user.active:
            raise AuthError("Authentication required")
        return user

    @staticmethod
    def require_admin(user: Optional[AdminUser]) -> AdminUser:
        """BR-10: only an active ADMIN may mutate configuration."""
        if user is None or not user.active:
            raise AuthError("Authentication required")
        if not user.can_write():
            raise ForbiddenError("Administrator role required for this action")
        return user
