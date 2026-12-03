"""Pure-Python security primitive and domain invariant tests (8 tests)."""
import pytest

from app.domain.exceptions import ValidationError
from app.domain.models import Feedback, Label
from app.domain.security import (
    LOCKOUT_SECONDS,
    MAX_FAILED_ATTEMPTS,
    LockoutState,
    generate_token,
    hash_password,
    hash_token,
    is_locked,
    register_failure,
    register_success,
    validate_password,
    validate_username,
    verify_csrf,
    verify_password,
)


def test_password_hash_and_verify_pbkdf2():
    h = hash_password("SecretPass123")
    assert h.startswith("pbkdf2_sha256$260000$")
    assert verify_password("SecretPass123", h) is True
    assert verify_password("WrongPass123", h) is False


def test_malformed_password_hash_never_authenticates():
    assert verify_password("anything", "not-a-valid-hash") is False
    assert verify_password("anything", "pbkdf2_sha256$100$aa$bb") is False
    assert verify_password("", hash_password("SecretPass123")) is False


def test_br13_lockout_state_machine():
    st = LockoutState()
    now = 1000.0
    for _ in range(MAX_FAILED_ATTEMPTS - 1):
        st = register_failure(st, now)
        assert not is_locked(st, now)
    st = register_failure(st, now)
    assert is_locked(st, now)
    assert st.locked_until == now + LOCKOUT_SECONDS
    assert st.failed_attempts == 0
    assert not is_locked(st, now + LOCKOUT_SECONDS + 1)
    assert register_success() == LockoutState(0, 0.0)


def test_username_validation():
    assert validate_username("Admin_01") == "admin_01"
    with pytest.raises(ValidationError):
        validate_username("ab")
    with pytest.raises(ValidationError):
        validate_username("-bad")


def test_password_policy_validation():
    assert validate_password("ValidPass99") == "ValidPass99"
    with pytest.raises(ValidationError):
        validate_password("short1a")
    with pytest.raises(ValidationError):
        validate_password("onlyletterslong")


def test_session_token_hash_and_csrf():
    tok = generate_token()
    assert len(tok) >= 32
    assert hash_token(tok) != tok and len(hash_token(tok)) == 64
    assert verify_csrf("abc123", "abc123") is True
    assert verify_csrf("abc123", "xyz") is False
    assert verify_csrf("", "") is False


def test_br11_feedback_same_label_rejected():
    with pytest.raises(ValueError):
        Feedback(1, 10, Label.SPAM, Label.SPAM, "same")


def test_br11_feedback_unknown_rejected():
    with pytest.raises(ValueError):
        Feedback(1, 10, Label.SPAM, Label.UNKNOWN, "bad")
