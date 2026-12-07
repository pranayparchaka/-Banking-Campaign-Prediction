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
