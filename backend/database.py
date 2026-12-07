import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker


# Load environment variables from the project root
PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


# Read MySQL configuration
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "bankingai_db")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD")

if not DB_PASSWORD:
    raise RuntimeError("DB_PASSWORD is missing from the .env file")


# Create the database connection
DATABASE_URL = URL.create(
    drivername="mysql+pymysql",
    username=DB_USER,
    password=DB_PASSWORD,
    host=DB_HOST,
    port=DB_PORT,
    database=DB_NAME,
)

TEST_DATABASE_NAME = "bankingai_migration_test_db"


def validate_test_database_url(test_database_url: str | None = None) -> URL:
    """Validate the explicit isolated MySQL URL without connecting."""
    raw_url = test_database_url if test_database_url is not None else os.getenv("TEST_DATABASE_URL")
    if not raw_url or not raw_url.strip():
        raise RuntimeError("TEST_DATABASE_URL is required for MySQL integration tests.")
    try:
        parsed = make_url(raw_url.strip())
    except Exception as exc:
        raise RuntimeError("TEST_DATABASE_URL is not a valid SQLAlchemy database URL.") from exc
    if parsed.drivername != "mysql+pymysql":
        raise RuntimeError("TEST_DATABASE_URL must use the mysql+pymysql driver.")
    if parsed.database != TEST_DATABASE_NAME:
        raise RuntimeError(
            f"TEST_DATABASE_URL must target {TEST_DATABASE_NAME}; refusing any other database."
        )
    return parsed


def create_test_engine():
    """Create an engine only from a validated TEST_DATABASE_URL."""
    return create_engine(validate_test_database_url(), pool_pre_ping=True)


def create_test_sessionmaker():
    """Create a session factory for explicitly configured integration tests."""
    return sessionmaker(bind=create_test_engine(), autoflush=False, autocommit=False)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
)


# Create reusable database sessions
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


# Base class for database models
class Base(DeclarativeBase):
    pass


# Dependency for FastAPI database operations
def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
