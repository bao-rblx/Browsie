"""Pure-Python security primitives: PBKDF2-SHA256 hashing, lockout state (BR-13),
username/password validation, session token hashing and double-submit CSRF helpers.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass

from .exceptions import ValidationError

PBKDF2_ITERATIONS = 260_000
SALT_BYTES = 16
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60  # 15 minutes (BR-13)
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")


@dataclass(frozen=True)
class LockoutState:
    failed_attempts: int = 0
    locked_until: float = 0.0


def is_locked(state: LockoutState, now: float) -> bool:
    return state.locked_until > now


def register_failure(state: LockoutState, now: float) -> LockoutState:
    """BR-13: count a failure; lock once the limit is reached, then reset the counter."""
    attempts = state.failed_attempts + 1
    if attempts >= MAX_FAILED_ATTEMPTS:
        return LockoutState(0, now + LOCKOUT_SECONDS)
    return LockoutState(attempts, state.locked_until)


def register_success() -> LockoutState:
    return LockoutState(0, 0.0)


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Hash a password with PBKDF2-SHA256 (260,000 iterations) and a per-account salt."""
    if not password:
        raise ValueError("Password must not be empty")
    salt = salt if salt is not None else secrets.token_bytes(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Constant-time verification; malformed hashes return False without throwing."""
    if not password or not stored_hash:
        return False
    try:
        scheme, iter_s, salt_hex, digest_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_s)
        if iterations < 10_000:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def validate_username(username: str) -> str:
    clean = (username or "").strip().lower()
    if not USERNAME_RE.match(clean):
        raise ValidationError(
            "Username must be 3-32 chars (a-z, 0-9, dot, dash, underscore) starting with a letter or digit.",
            field="username",
        )
    return clean


def validate_password(password: str) -> str:
    if not password or len(password) < 10:
        raise ValidationError("Password must be at least 10 characters.", field="password")
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        raise ValidationError("Password must contain at least one letter and one digit.", field="password")
    return password


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def verify_csrf(cookie_token: str, submitted_token: str) -> bool:
    if not cookie_token or not submitted_token:
        return False
    return hmac.compare_digest(cookie_token, submitted_token)
