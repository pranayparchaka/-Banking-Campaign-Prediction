"""Opt-in MySQL integration fixtures.

These fixtures are intentionally not autouse. Unit tests must remain offline,
and integration tests must explicitly opt into the isolated test database.
"""

import pytest
from sqlalchemy.orm import sessionmaker

from backend.database import TEST_DATABASE_NAME, create_test_engine, get_db, validate_test_database_url
from backend.main import app


@pytest.fixture(scope="session")
def test_db_engine():
    """Create an engine only when a test explicitly requests MySQL integration."""
    engine = create_test_engine()
    with engine.connect() as connection:
        selected_database = connection.exec_driver_sql("SELECT DATABASE()").scalar_one_or_none()
        if selected_database != TEST_DATABASE_NAME:
            raise RuntimeError("Integration fixture refused an unexpected isolated test database.")
    yield engine
    engine.dispose()


@pytest.fixture()
def test_db_session(test_db_engine):
    """Provide a transaction-scoped isolated session and roll it back afterward."""
    connection = test_db_engine.connect()
    transaction = connection.begin()
    session = sessionmaker(bind=connection, autoflush=False, autocommit=False)()
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def override_test_db(test_db_engine):
    """Override FastAPI's DB dependency with the verified test engine."""
    factory = sessionmaker(bind=test_db_engine, autoflush=False, autocommit=False)

    def _override():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override
    try:
        yield app
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture()
def validated_test_database_url(monkeypatch):
    """Expose URL validation for tests without opening a database connection."""
    return validate_test_database_url
