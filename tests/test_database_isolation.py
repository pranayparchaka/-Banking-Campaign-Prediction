"""Offline tests for strict test-database URL isolation."""

import pytest

from backend.database import TEST_DATABASE_NAME, validate_test_database_url


def test_accepts_only_the_isolated_migration_test_database():
    url = validate_test_database_url(
        "mysql+pymysql://user:password@127.0.0.1:3306/bankingai_migration_test_db"
    )
    assert TEST_DATABASE_NAME == "bankingai_migration_test_db"
    assert url.database == TEST_DATABASE_NAME
    assert url.drivername == "mysql+pymysql"


@pytest.mark.parametrize(
    "value",
    [
        "",
        "sqlite:///bankingai_migration_test_db",
        "mysql+pymysql://user:password@127.0.0.1:3306/bankingai_db",
        "mysql+pymysql://user:password@127.0.0.1:3306/bankingai_test_db",
        "mysql+pymysql://user:password@127.0.0.1:3306/other_database",
        "mysql://user:password@127.0.0.1:3306/bankingai_migration_test_db",
        "mysql+pymysql://user:password@127.0.0.1:3306",
    ],
)
def test_rejects_missing_wrong_driver_and_non_test_databases(value):
    with pytest.raises(RuntimeError):
        validate_test_database_url(value)


def test_missing_environment_value_is_rejected(monkeypatch):
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL is required"):
        validate_test_database_url()
