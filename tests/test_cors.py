"""Focused CORS configuration tests."""

import pytest
from fastapi.middleware.cors import CORSMiddleware

from backend.main import (
    ALLOWED_CORS_HEADERS,
    ALLOWED_CORS_METHODS,
    DEFAULT_CORS_ALLOWED_ORIGINS,
    PRODUCTION_CORS_ALLOWED_ORIGINS,
    get_cors_allowed_origins,
)


def test_default_cors_origins_include_production_and_verified_local_frontends(monkeypatch):
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    monkeypatch.setenv("APP_ENV", "development")

    origins = get_cors_allowed_origins()

    assert origins == list(DEFAULT_CORS_ALLOWED_ORIGINS)
    assert "https://banking-campaign-api-quhk.onrender.com" in origins
    assert "http://localhost:5500" in origins
    assert "http://127.0.0.1:5500" in origins


def test_production_defaults_allow_only_same_render_origin(monkeypatch):
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    monkeypatch.setenv("APP_ENV", "production")

    assert get_cors_allowed_origins() == list(PRODUCTION_CORS_ALLOWED_ORIGINS)


def test_configured_origins_allow_explicit_future_frontend(monkeypatch):
    monkeypatch.setenv(
        "CORS_ALLOWED_ORIGINS",
        "https://dashboard.example.com, http://localhost:5500/",
    )

    assert get_cors_allowed_origins() == [
        "https://dashboard.example.com",
        "http://localhost:5500",
    ]


def test_unapproved_origin_is_not_in_allowlist(monkeypatch):
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    monkeypatch.setenv("APP_ENV", "development")

    assert "https://unapproved.example.com" not in get_cors_allowed_origins()


@pytest.mark.parametrize("value", ["*", "https://*.example.com", "null", "localhost:5500"])
def test_wildcard_or_invalid_origins_are_rejected(monkeypatch, value):
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", value)

    with pytest.raises(ValueError):
        get_cors_allowed_origins()


def test_cors_policy_restricts_methods_and_headers():
    assert ALLOWED_CORS_METHODS == ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    assert ALLOWED_CORS_HEADERS == ["Accept", "Authorization", "Content-Type"]


def test_fastapi_middleware_uses_restricted_policy():
    from backend.main import app

    cors = next(middleware for middleware in app.user_middleware if middleware.cls is CORSMiddleware)
    options = cors.kwargs

    assert options["allow_origins"] == list(DEFAULT_CORS_ALLOWED_ORIGINS)
    assert options["allow_methods"] == ALLOWED_CORS_METHODS
    assert options["allow_headers"] == ALLOWED_CORS_HEADERS
    assert options["allow_credentials"] is False
