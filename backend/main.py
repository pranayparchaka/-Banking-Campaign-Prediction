"""FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text

from .database import engine
from .data_service import ProjectDataService
from .explanation_service import ExplanationService
from .ml_service import BankingModelService
from .routes import router

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = PROJECT_ROOT / "frontend"

DEFAULT_CORS_ALLOWED_ORIGINS = (
    "https://banking-campaign-api-quhk.onrender.com",
    "http://localhost:5500",
    "http://127.0.0.1:5500",
)
PRODUCTION_CORS_ALLOWED_ORIGINS = (
    "https://banking-campaign-api-quhk.onrender.com",
)
ALLOWED_CORS_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
ALLOWED_CORS_HEADERS = ["Accept", "Authorization", "Content-Type"]


def _normalize_cors_origin(origin: str) -> str:
    """Validate and normalize one explicit browser origin."""
    normalized = origin.strip().rstrip("/")
    if not normalized or normalized == "*" or "*" in normalized:
        raise ValueError("CORS_ALLOWED_ORIGINS must contain explicit origins, not wildcard values.")

    parsed = urlsplit(normalized)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.path
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        raise ValueError(f"Invalid CORS origin: {origin!r}")
    return normalized


def get_cors_allowed_origins() -> list[str]:
    """Return the explicit CORS allowlist from configuration or safe defaults."""
    configured = os.getenv("CORS_ALLOWED_ORIGINS")
    if not configured or not configured.strip():
        environment = os.getenv("APP_ENV", "development").strip().lower()
        if environment == "production":
            return list(PRODUCTION_CORS_ALLOWED_ORIGINS)
        return list(DEFAULT_CORS_ALLOWED_ORIGINS)

    origins = [_normalize_cors_origin(value) for value in configured.split(",")]
    if not origins:
        raise ValueError("CORS_ALLOWED_ORIGINS must contain at least one origin.")
    return list(dict.fromkeys(origins))


def _json_safe(value):
    """Recursively convert validation details into JSON-safe values."""
    if isinstance(value, BaseException):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


REQUIRED_SCHEMA_TABLES = frozenset(
    {
        "users",
        "customers",
        "campaigns",
        "campaign_customers",
        "predictions",
        "contact_logs",
    }
)
EXPECTED_ALEMBIC_REVISION = "20261129_01"


def verify_production_schema(db_engine=None) -> None:
    """Verify required tables and Alembic head revision before serving production traffic."""
    target_engine = db_engine or engine
    table_names = set(inspect(target_engine).get_table_names())
    missing_tables = sorted(REQUIRED_SCHEMA_TABLES - table_names)
    if missing_tables:
        raise RuntimeError(
            "Production database schema is incomplete; missing tables: "
            + ", ".join(missing_tables)
            + ". Run 'alembic upgrade head' against the target database."
        )
    if "alembic_version" not in table_names:
        raise RuntimeError(
            "Production database is missing the 'alembic_version' table. "
            "Run 'alembic upgrade head' against the target database."
        )
    with target_engine.connect() as connection:
        revisions = [
            row[0]
            for row in connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).fetchall()
        ]
    if EXPECTED_ALEMBIC_REVISION not in revisions:
        raise RuntimeError(
            f"Production database Alembic revision {revisions!r} does not match "
            f"expected head {EXPECTED_ALEMBIC_REVISION!r}. Run 'alembic upgrade head'."
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("APP_ENV", "development").strip().lower() == "production":
        verify_production_schema()
    app.state.model_service = BankingModelService(PROJECT_ROOT)
    app.state.data_service = ProjectDataService(PROJECT_ROOT)
    app.state.explanation_service = ExplanationService(PROJECT_ROOT, app.state.model_service)
    yield


app = FastAPI(
    title="Banking Campaign Response Prediction API",
    description="Prediction, calibrated probability estimation, customer prioritization, and contact capacity analysis.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_allowed_origins(),
    allow_credentials=False,
    allow_methods=ALLOWED_CORS_METHODS,
    allow_headers=ALLOWED_CORS_HEADERS,
    max_age=600,
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Request validation failed.",
                "details": _json_safe(exc.errors()),
            }
        },
    )


app.include_router(router)
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")

