"""Isolated security regression tests that do not use production data."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from backend import auth
from backend.auth_dependencies import get_current_user, require_roles


def test_access_token_contains_only_required_identity_claims(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "s" * 32)

    token, expires_in = auth.create_access_token(7)
    claims = jwt.decode(token, "s" * 32, algorithms=["HS256"])

    assert set(claims) == {"sub", "iat", "exp"}
    assert claims["sub"] == "7"
    assert expires_in == 1800
    assert auth.decode_access_token(token) == 7


def test_invalid_and_expired_tokens_are_rejected(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "s" * 32)

    with pytest.raises(HTTPException) as invalid:
        auth.decode_access_token("not-a-jwt")
    assert invalid.value.status_code == 401

    expired = jwt.encode(
        {
            "sub": "7",
            "iat": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
            "exp": int((datetime.now(timezone.utc) - timedelta(minutes=30)).timestamp()),
        },
        "s" * 32,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as expired_error:
        auth.decode_access_token(expired)
    assert expired_error.value.status_code == 401


def test_missing_or_weak_secret_is_configuration_error(monkeypatch):
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        auth.create_access_token(1)

    monkeypatch.setenv("JWT_SECRET_KEY", "too-short")
    with pytest.raises(RuntimeError):
        auth.create_access_token(1)


def test_malformed_password_hash_fails_closed():
    assert auth.verify_password("any-password", "DEMO_ONLY_REPLACE_WITH_REAL_HASH") is False
    assert auth.verify_password("any-password", "not-a-valid-password-hash") is False


@pytest.mark.parametrize("user", [None, SimpleNamespace(user_id=7, is_active=False)])
def test_deleted_or_inactive_users_are_rejected(monkeypatch, user):
    monkeypatch.setenv("JWT_SECRET_KEY", "s" * 32)
    token, _ = auth.create_access_token(7)

    class Query:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return user

    fake_db = SimpleNamespace(query=lambda *_: Query())
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

    with pytest.raises(HTTPException) as error:
        get_current_user(credentials=credentials, db=fake_db)
    assert error.value.status_code == 401


def test_role_dependency_uses_current_database_user():
    current_user = SimpleNamespace(role="staff")
    dependency = require_roles("admin")

    with pytest.raises(HTTPException) as error:
        dependency(current_user=current_user)
    assert error.value.status_code == 403
