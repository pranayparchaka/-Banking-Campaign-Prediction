"""Isolated tests for scripts/reconcile_production_schema.py.

Covers:
- Fresh empty schema creation and idempotent reruns (isolated SQLite).
- Partial schema with pre-existing tables/data and missing 20261129_01 column.
- Conflicting column type/nullability detection (stops safely without stamping).
- MySQL/TiDB implicit FK-index handling (prevents 1061 Duplicate key name).
- Production safety gates (bankingai_prod enforcement and explicit confirmation).
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.schema import CreateIndex, CreateTable

from backend.database import Base
from scripts.reconcile_production_schema import (
    PRODUCTION_DATABASE_NAME,
    TABLE_ORDER,
    TARGET_ALEMBIC_REVISION,
    _build_create_table_ddl,
    _build_ddl_metadata,
    reconcile_schema,
)


def test_fresh_empty_schema_creation_and_idempotent_rerun(tmp_path):
    db_file = tmp_path / "fresh.db"
    engine = create_engine(f"sqlite:///{db_file}")

    dry = reconcile_schema(engine, mode="isolated", apply=False, confirm_database="fresh")
    assert dry.missing_tables == list(TABLE_ORDER)
    assert dry.created_tables == []
    assert dry.schema_verified is False

    applied = reconcile_schema(engine, mode="isolated", apply=True, confirm_database="fresh")
    assert applied.created_tables == list(TABLE_ORDER)
    assert applied.schema_verified is True
    assert applied.alembic_recorded is True
    assert applied.alembic_status == "recorded_head"
    assert applied.conflicts == []

    rerun = reconcile_schema(engine, mode="isolated", apply=True, confirm_database="fresh")
    assert rerun.missing_tables == []
    assert rerun.created_tables == []
    assert rerun.schema_verified is True
    assert rerun.alembic_recorded is False
    assert rerun.alembic_status == "already_at_head"
    engine.dispose()


def test_partial_schema_preserves_existing_data_and_adds_missing_objects(tmp_path):
    db_file = tmp_path / "partial.db"
    engine = create_engine(f"sqlite:///{db_file}")

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE users ("
                "user_id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "full_name VARCHAR(100) NOT NULL, "
                "email VARCHAR(150) NOT NULL, "
                "password_hash VARCHAR(255) NOT NULL, "
                "role VARCHAR(30) NOT NULL DEFAULT 'campaign_manager', "
                "is_active BOOLEAN NOT NULL DEFAULT 1, "
                "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, "
                "CONSTRAINT email UNIQUE (email))"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE campaigns ("
                "campaign_id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "campaign_name VARCHAR(150) NOT NULL, "
                "description TEXT, "
                "start_date DATE, "
                "end_date DATE, "
                "status VARCHAR(20) NOT NULL DEFAULT 'planned', "
                "created_by INTEGER NOT NULL REFERENCES users(user_id), "
                "created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            )
        )
        conn.execute(
            text("CREATE INDEX fk_campaign_creator ON campaigns (created_by)")
        )
        conn.execute(
            text(
                "INSERT INTO users (full_name, email, password_hash, role, is_active) "
                "VALUES ('Existing Admin', 'admin@example.com', 'hash', 'admin', 1)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO campaigns (campaign_name, status, created_by) "
                "VALUES ('Existing Campaign', 'active', 1)"
            )
        )

    applied = reconcile_schema(engine, mode="isolated", apply=True, confirm_database="partial")
    assert applied.conflicts == []
    assert applied.schema_verified is True
    assert set(applied.created_tables) == {
        "customers",
        "campaign_customers",
        "predictions",
        "contact_logs",
    }

    with engine.connect() as conn:
        user_count = conn.execute(text("SELECT COUNT(*) FROM users")).scalar()
        camp_name = conn.execute(text("SELECT campaign_name FROM campaigns")).scalar()
    assert user_count == 1
    assert camp_name == "Existing Campaign"
    engine.dispose()


def test_partial_campaign_customers_adds_assigned_to_user_id(tmp_path):
    db_file = tmp_path / "cc_upgrade.db"
    engine = create_engine(f"sqlite:///{db_file}")

    with engine.begin() as conn:
        ddl_meta = _build_ddl_metadata("sqlite")
        for t in ("users", "customers", "campaigns"):
            ddl_meta.tables[t].create(bind=conn)
        conn.execute(
            text(
                "CREATE TABLE campaign_customers ("
                "campaign_customer_id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "campaign_id INTEGER NOT NULL REFERENCES campaigns(campaign_id) ON DELETE CASCADE, "
                "customer_pk INTEGER NOT NULL REFERENCES customers(customer_pk) ON DELETE CASCADE, "
                "assignment_status VARCHAR(20) NOT NULL DEFAULT 'assigned', "
                "assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, "
                "UNIQUE (campaign_id, customer_pk))"
            )
        )
        conn.execute(text("CREATE INDEX fk_cc_customer ON campaign_customers (customer_pk)"))

    applied = reconcile_schema(engine, mode="isolated", apply=True, confirm_database="cc_upgrade")
    assert "campaign_customers.assigned_to_user_id" in applied.added_columns
    assert "ix_campaign_customers_assigned_to_user_id" in applied.added_indexes
    cols = {c["name"] for c in inspect(engine).get_columns("campaign_customers")}
    assert "assigned_to_user_id" in cols
    engine.dispose()


def test_conflicting_column_definition_stops_safely_before_stamping(tmp_path):
    db_file = tmp_path / "conflict.db"
    engine = create_engine(f"sqlite:///{db_file}")

    with engine.begin() as conn:
        # Incompatible nullable=True on users.email
        conn.execute(
            text(
                "CREATE TABLE users ("
                "user_id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "full_name VARCHAR(100) NOT NULL, "
                "email VARCHAR(150) NULL, "
                "password_hash VARCHAR(255) NOT NULL, "
                "role VARCHAR(30) NOT NULL DEFAULT 'campaign_manager', "
                "is_active BOOLEAN NOT NULL DEFAULT 1, "
                "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
        )

    result = reconcile_schema(engine, mode="isolated", apply=True, confirm_database="conflict")
    assert result.schema_verified is False
    assert result.alembic_recorded is False
    assert result.alembic_status == "aborted_schema_conflicts"
    assert any("users.email" in msg for msg in result.conflicts)
    assert "alembic_version" not in inspect(engine).get_table_names()
    engine.dispose()


def test_mysql_tidb_ddl_omits_duplicate_fk_named_indexes():
    """Verify MySQL/TiDB DDL does not emit CREATE INDEX for FK-backed index names (prevents 1061)."""
    from sqlalchemy.dialects import mysql

    dialect = mysql.dialect()
    for table_name, fk_index_name in (
        ("campaigns", "fk_campaign_creator"),
        ("campaign_customers", "fk_cc_customer"),
        ("predictions", "fk_prediction_user"),
        ("contact_logs", "fk_contact_user"),
    ):
        ddl_table = _build_create_table_ddl(Base.metadata.tables[table_name], "mysql")
        create_sql = str(CreateTable(ddl_table).compile(dialect=dialect))
        assert f"CONSTRAINT {fk_index_name} FOREIGN KEY" in create_sql
        emitted_indexes = [
            str(CreateIndex(idx).compile(dialect=dialect))
            for idx in ddl_table.indexes
        ]
        assert not any(fk_index_name in sql for sql in emitted_indexes), (
            f"Duplicate CREATE INDEX emitted for {fk_index_name}: {emitted_indexes}"
        )


def test_production_mode_refuses_non_prod_database_and_missing_confirmation(tmp_path):
    db_file = tmp_path / "nonprod.db"
    engine = create_engine(f"sqlite:///{db_file}")

    with pytest.raises(RuntimeError, match="expected 'bankingai_prod'"):
        reconcile_schema(engine, mode="production", apply=False, confirm_database="bankingai_test_db")

    with pytest.raises(RuntimeError, match="requires --confirm-database bankingai_prod"):
        reconcile_schema(
            engine,
            mode="production",
            apply=True,
            confirm_database="bankingai_db",
        )
    engine.dispose()


def test_stale_inspector_cache_does_not_cause_duplicate_create_table(tmp_path, monkeypatch):
    """Simulate a stale SQLAlchemy inspector cache returning [] while users already exists."""
    import scripts.reconcile_production_schema as rec

    db_file = tmp_path / "stale_cache.db"
    engine = create_engine(f"sqlite:///{db_file}")

    with engine.begin() as conn:
        _build_ddl_metadata("sqlite").tables["users"].create(bind=conn)

    real_inspect = rec.inspect

    class _StaleInspectorProxy:
        def __init__(self, inner):
            self._inner = inner
            self.cleared = False

        @property
        def dialect(self):
            return self._inner.dialect

        def clear_cache(self):
            self.cleared = True
            if hasattr(self._inner, "clear_cache"):
                self._inner.clear_cache()

        def get_table_names(self, *args, **kwargs):
            # Simulate stale cache returning empty list even though users exists
            return []

        def __getattr__(self, name):
            return getattr(self._inner, name)

    proxies = []

    def _stale_inspect(conn):
        proxy = _StaleInspectorProxy(real_inspect(conn))
        proxies.append(proxy)
        return proxy

    monkeypatch.setattr(rec, "inspect", _stale_inspect)

    # Dry-run must detect users via uncached _table_exists and report only the 5 missing tables
    dry = reconcile_schema(engine, mode="isolated", apply=False, confirm_database="stale_cache")
    assert "users" not in dry.missing_tables
    assert len(dry.missing_tables) == 5

    # Apply must NOT attempt CREATE TABLE users (would fail) and must create only the 5 missing tables
    applied = reconcile_schema(engine, mode="isolated", apply=True, confirm_database="stale_cache")
    assert "users" not in applied.created_tables
    assert len(applied.created_tables) == 5
    assert applied.schema_verified is True
    assert any(p.cleared for p in proxies)
    engine.dispose()


def test_mysql_tidb_information_schema_detection_skips_existing_users(monkeypatch):
    """Simulate MySQL/TiDB connection where bankingai_prod.users already exists."""
    import scripts.reconcile_production_schema as rec

    seen_queries = []

    class _FakeScalarResult:
        def __init__(self, val=None, rows=None):
            self._val = val
            self._rows = rows or []

        def scalar(self):
            return self._val

        def scalar_one_or_none(self):
            return self._val

        def fetchall(self):
            return list(self._rows)

    class _FakeMySQLDialect:
        name = "mysql"

    class _FakeMySQLConnection:
        dialect = _FakeMySQLDialect()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, stmt, params=None):
            sql = str(stmt)
            seen_queries.append((sql, params))
            if "SELECT DATABASE()" in sql:
                return _FakeScalarResult(val="bankingai_prod")
            if "SELECT TABLE_NAME FROM information_schema.TABLES" in sql:
                assert params == {"schema_name": "bankingai_prod"}
                return _FakeScalarResult(rows=[("users",), ("campaigns",)])
            if "SELECT COUNT(*) FROM information_schema.TABLES" in sql:
                assert params["schema_name"] == "bankingai_prod"
                exists = 1 if params["table_name"].lower() in {"users", "campaigns"} else 0
                return _FakeScalarResult(val=exists)
            raise AssertionError(f"Unexpected SQL: {sql}")

    class _FakeMySQLEngine:
        def connect(self):
            return _FakeMySQLConnection()

    class _DummyInspector:
        dialect = _FakeMySQLDialect()

        def clear_cache(self):
            pass

    monkeypatch.setattr(rec, "inspect", lambda _conn: _DummyInspector())

    dry = reconcile_schema(_FakeMySQLEngine(), mode="production", apply=False)
    assert "users" not in dry.missing_tables
    assert "campaigns" not in dry.missing_tables
    assert dry.missing_tables == ["customers", "campaign_customers", "predictions", "contact_logs"]
    assert any("information_schema.TABLES" in sql for sql, _ in seen_queries)
    assert dry.limitations


def test_production_apply_requires_ack_when_tidb_check_constraints_disabled(monkeypatch) -> None:
    from sqlalchemy import event, inspect as sa_inspect
    import scripts.reconcile_production_schema as rec

    engine = create_engine("sqlite:///:memory:")
    ddl_meta = rec._build_ddl_metadata("sqlite")
    with engine.begin() as conn:
        for table_name in ("users", "customers", "campaigns"):
            ddl_meta.tables[table_name].create(bind=conn)

    monkeypatch.setattr(
        rec,
        "_verify_target_database",
        lambda _conn, _mode, _confirm: "bankingai_prod",
    )
    monkeypatch.setattr(
        rec,
        "_inspect_check_constraint_mode",
        lambda _conn: (False, "disabled (tidb_enable_check_constraint=0)"),
    )

    executed_sql: list[str] = []
    commit_count = 0

    @event.listens_for(engine, "before_cursor_execute")
    def _record_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
        executed_sql.append(statement)

    @event.listens_for(engine, "commit")
    def _record_commit(_conn):
        nonlocal commit_count
        commit_count += 1

    # Dry-run remains read-only and reports missing tables + CHECK limitation.
    dry = rec.reconcile_schema(
        engine,
        mode="production",
        apply=False,
        confirm_database="bankingai_prod",
        acknowledge_app_check_constraints=False,
    )
    assert dry.dry_run is True
    assert dry.missing_tables == ["campaign_customers", "predictions", "contact_logs"]
    assert dry.alembic_status == "dry_run_pending_tables"
    assert any("NOT enforced" in item for item in dry.limitations)
    assert commit_count == 0

    # Production apply without ack must abort BEFORE any CREATE, ALTER, INSERT, or commit.
    executed_sql.clear()
    blocked = reconcile_schema(
        engine,
        mode="production",
        apply=True,
        confirm_database="bankingai_prod",
        acknowledge_app_check_constraints=False,
    )
    assert blocked.schema_verified is False
    assert blocked.alembic_recorded is False
    assert blocked.alembic_status == "aborted_check_constraint_ack_required"
    assert blocked.created_tables == []
    assert blocked.added_columns == []
    assert blocked.added_indexes == []
    assert blocked.added_foreign_keys == []
    assert any("--acknowledge-app-check-constraints" in item for item in blocked.conflicts)
    assert any("NOT enforced" in item for item in blocked.limitations)
    assert commit_count == 0
    assert not any(
        kw in stmt.upper()
        for stmt in executed_sql
        for kw in ("CREATE ", "ALTER ", "INSERT ")
    )
    assert set(sa_inspect(engine).get_table_names()) == {"users", "customers", "campaigns"}

    # Production apply WITH ack creates missing tables, validates schema, and stamps 20261129_01.
    allowed = reconcile_schema(
        engine,
        mode="production",
        apply=True,
        confirm_database="bankingai_prod",
        acknowledge_app_check_constraints=True,
    )
    assert allowed.schema_verified is True
    assert allowed.alembic_recorded is True
    assert allowed.alembic_status == "recorded_head"
    assert allowed.created_tables == ["campaign_customers", "predictions", "contact_logs"]
    assert allowed.check_constraints_enforced == "disabled (tidb_enable_check_constraint=0)"
    assert any("NOT enforced" in item for item in allowed.limitations)
    assert allowed.conflicts == []
    assert commit_count >= 1
