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


class _FakeInspector:
    def __init__(self, tables):
        self._tables = tables

    def get_table_names(self):
        return list(self._tables)


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class _FakeConnection:
    def __init__(self, revisions):
        self._revisions = revisions

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, statement):
        return _FakeResult([(rev,) for rev in self._revisions])


class _FakeEngine:
    def __init__(self, revisions):
        self._revisions = revisions

    def connect(self):
        return _FakeConnection(self._revisions)


def test_verify_production_schema_rejects_missing_tables(monkeypatch):
    from backend import main as backend_main

    monkeypatch.setattr(
        backend_main,
        "inspect",
        lambda _engine: _FakeInspector(["campaigns", "alembic_version"]),
    )
    with pytest.raises(RuntimeError, match="missing tables: .*users"):
        backend_main.verify_production_schema(_FakeEngine(["20261129_01"]))


def test_verify_production_schema_rejects_incorrect_alembic_revision(monkeypatch):
    from backend import main as backend_main

    all_tables = sorted(backend_main.REQUIRED_SCHEMA_TABLES | {"alembic_version"})
    monkeypatch.setattr(
        backend_main,
        "inspect",
        lambda _engine: _FakeInspector(all_tables),
    )
    with pytest.raises(RuntimeError, match="does not match expected head"):
        backend_main.verify_production_schema(_FakeEngine(["20261128_00_initial_schema"]))


def test_verify_production_schema_accepts_valid_head_schema(monkeypatch):
    from backend import main as backend_main

    all_tables = sorted(backend_main.REQUIRED_SCHEMA_TABLES | {"alembic_version"})
    monkeypatch.setattr(
        backend_main,
        "inspect",
        lambda _engine: _FakeInspector(all_tables),
    )
    backend_main.verify_production_schema(_FakeEngine(["20261129_01"]))
