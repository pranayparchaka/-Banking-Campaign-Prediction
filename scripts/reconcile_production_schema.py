"""Idempotent, dry-run-first schema reconciliation tool for bankingai_prod.

Safety guarantees:
- Never uses Base.metadata.create_all().
- Never drops, truncates, or overwrites existing tables or rows.
- Avoids MySQL/TiDB error 1061 by not emitting duplicate CREATE INDEX DDL
  for indexes that share a ForeignKeyConstraint name.
- Validates all tables, columns, nullability, indexes, unique constraints,
  and foreign keys before recording Alembic revision 20261129_01.
- Does NOT claim database-level CHECK constraint parity when TiDB
  tidb_enable_check_constraint is disabled; requires explicit acknowledgement
  of application-enforced CHECK validation before stamping in production.
- Never prints database credentials or connection strings.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import os
import sys
from typing import Any

import sqlalchemy as sa
from sqlalchemy import MetaData, inspect, text
from sqlalchemy.engine import Connection, Engine

from backend import models  # noqa: F401 - register ORM models
from backend.database import Base, engine as default_engine


PRODUCTION_DATABASE_NAME = "bankingai_prod"
TARGET_ALEMBIC_REVISION = "20261129_01"
TABLE_ORDER = (
    "users",
    "customers",
    "campaigns",
    "campaign_customers",
    "predictions",
    "contact_logs",
)


@dataclass
class ReconciliationReport:
    database_name: str
    dry_run: bool
    missing_tables: list[str] = field(default_factory=list)
    created_tables: list[str] = field(default_factory=list)
    added_columns: list[str] = field(default_factory=list)
    added_indexes: list[str] = field(default_factory=list)
    added_foreign_keys: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    check_constraints_enforced: str = "unverified"
    schema_verified: bool = False
    alembic_recorded: bool = False
    alembic_status: str = "not_checked"


def _normalize_type(type_obj: Any) -> str:
    """Normalize SQLAlchemy/MySQL/SQLite column types into comparable families."""
    name = str(type_obj).upper().split("(")[0].strip()
    if "TINYINT" in name:
        return "TINYINT" if "BOOLEAN" not in name else "BOOLEAN"
    if "BOOL" in name:
        return "BOOLEAN"
    if "BIGINT" in name:
        return "BIGINT"
    if "INT" in name:
        return "INTEGER"
    if "NUMERIC" in name or "DECIMAL" in name:
        return "NUMERIC"
    if "VARCHAR" in name or "STRING" in name:
        return "VARCHAR"
    if "TEXT" in name:
        return "TEXT"
    if "TIMESTAMP" in name or "DATETIME" in name:
        return "TIMESTAMP"
    if "DATE" in name:
        return "DATE"
    return name


def _fk_constraint_names(table: sa.Table) -> set[str]:
    return {
        c.name
        for c in table.constraints
        if isinstance(c, sa.ForeignKeyConstraint) and c.name
    }


def _adapt_column_type(col_type: Any, dialect_name: str) -> Any:
    """Keep MySQL types for MySQL/TiDB; map dialect-specific types for SQLite tests."""
    if dialect_name in {"mysql", "mariadb"}:
        return col_type
    norm = _normalize_type(col_type)
    if norm in {"TINYINT", "INTEGER", "BIGINT"}:
        return sa.Integer()
    if norm == "TIMESTAMP":
        return sa.TIMESTAMP()
    return col_type


def _build_ddl_metadata(dialect_name: str) -> MetaData:
    """Build a shared MetaData copy safe for MySQL/TiDB DDL without duplicate FK indexes."""
    temp_meta = MetaData()
    for table_name in TABLE_ORDER:
        table = Base.metadata.tables[table_name]
        fk_names = _fk_constraint_names(table)
        cols = [
            sa.Column(
                col.name,
                _adapt_column_type(col.type, dialect_name),
                primary_key=col.primary_key,
                autoincrement=col.autoincrement,
                nullable=col.nullable,
                server_default=col.server_default,
            )
            for col in table.columns
        ]

        constraints: list[sa.Constraint] = []
        for const in table.constraints:
            if isinstance(const, sa.UniqueConstraint):
                constraints.append(
                    sa.UniqueConstraint(*[c.name for c in const.columns], name=const.name)
                )
            elif isinstance(const, sa.CheckConstraint):
                constraints.append(sa.CheckConstraint(const.sqltext, name=const.name))
            elif isinstance(const, sa.ForeignKeyConstraint):
                ondelete = const.elements[0].ondelete if const.elements else None
                onupdate = const.elements[0].onupdate if const.elements else None
                constraints.append(
                    sa.ForeignKeyConstraint(
                        [c.name for c in const.columns],
                        [e.target_fullname for e in const.elements],
                        name=const.name,
                        ondelete=ondelete,
                        onupdate=onupdate,
                    )
                )

        kwargs: dict[str, Any] = {}
        if dialect_name in {"mysql", "mariadb"}:
            kwargs = {
                "mysql_engine": "InnoDB",
                "mysql_charset": "utf8mb4",
                "mysql_collate": "utf8mb4_0900_ai_ci",
            }

        new_table = sa.Table(table.name, temp_meta, *cols, *constraints, **kwargs)
        for idx in table.indexes:
            # MySQL/InnoDB/TiDB implicitly creates an index with the FK's name;
            # emitting CREATE INDEX with the same name raises 1061 Duplicate key name.
            if dialect_name in {"mysql", "mariadb"} and idx.name in fk_names:
                continue
            sa.Index(idx.name, *[new_table.c[c.name] for c in idx.columns], unique=idx.unique)
    return temp_meta


def _build_create_table_ddl(table: sa.Table, dialect_name: str) -> sa.Table:
    """Return a standalone DDL Table from the shared DDL MetaData."""
    return _build_ddl_metadata(dialect_name).tables[table.name]


def _existing_index_columns(
    inspector: Any, table_name: str, *, schema: str | None = None
) -> tuple[set[str], set[tuple[str, ...]], set[tuple[str, ...]]]:
    indexes = inspector.get_indexes(table_name, schema=schema)
    names = {idx["name"] for idx in indexes if idx.get("name")}
    col_sets = {tuple(idx.get("column_names") or ()) for idx in indexes}
    unique_cols = {
        tuple(idx.get("column_names") or ())
        for idx in indexes
        if idx.get("unique")
    }
    for uq in inspector.get_unique_constraints(table_name, schema=schema):
        if uq.get("name"):
            names.add(uq["name"])
        cols_tuple = tuple(uq.get("column_names") or ())
        col_sets.add(cols_tuple)
        unique_cols.add(cols_tuple)
    return names, col_sets, unique_cols


def _existing_fk_signatures(
    inspector: Any, table_name: str, *, schema: str | None = None
) -> set[tuple[tuple[str, ...], str, tuple[str, ...]]]:
    sigs = set()
    for fk in inspector.get_foreign_keys(table_name, schema=schema):
        sigs.add(
            (
                tuple(fk.get("constrained_columns") or ()),
                str(fk.get("referred_table") or ""),
                tuple(fk.get("referred_columns") or ()),
            )
        )
    return sigs


def _types_compatible(expected_type: Any, actual_type: Any, dialect_name: str) -> bool:
    exp_norm = _normalize_type(expected_type)
    act_norm = _normalize_type(actual_type)
    if exp_norm == act_norm:
        return True
    if dialect_name == "sqlite" and exp_norm in {"TINYINT", "BIGINT", "INTEGER"} and act_norm == "INTEGER":
        return True
    return False


def _fresh_inspector(connection: Connection) -> Any:
    """Return a SQLAlchemy Inspector with any connection-level reflection cache cleared."""
    inspector = inspect(connection)
    if hasattr(inspector, "clear_cache"):
        inspector.clear_cache()
    return inspector


def _list_existing_tables(connection: Connection, db_name: str) -> set[str]:
    """Query existing base tables directly from the active connection without @reflection.cache."""
    dialect_name = connection.dialect.name
    if dialect_name in {"mysql", "mariadb"}:
        rows = connection.execute(
            text(
                "SELECT TABLE_NAME FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = :schema_name AND UPPER(TABLE_TYPE) = 'BASE TABLE'"
            ),
            {"schema_name": db_name},
        ).fetchall()
        return {str(row[0]).lower() for row in rows}
    if dialect_name == "sqlite":
        rows = connection.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'table'")
        ).fetchall()
        return {str(row[0]).lower() for row in rows}
    return {name.lower() for name in _fresh_inspector(connection).get_table_names()}


def _table_exists(connection: Connection, table_name: str, db_name: str) -> bool:
    """Uncached per-table existence check scoped to the exact active database/schema."""
    dialect_name = connection.dialect.name
    if dialect_name in {"mysql", "mariadb"}:
        count = connection.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = :schema_name AND LOWER(TABLE_NAME) = LOWER(:table_name)"
            ),
            {"schema_name": db_name, "table_name": table_name},
        ).scalar()
        return bool(count)
    if dialect_name == "sqlite":
        count = connection.execute(
            text(
                "SELECT COUNT(*) FROM sqlite_master "
                "WHERE type = 'table' AND LOWER(name) = LOWER(:table_name)"
            ),
            {"table_name": table_name},
        ).scalar()
        return bool(count)
    return table_name.lower() in _list_existing_tables(connection, db_name)


def validate_existing_schema(
    inspector: Any,
    report: ReconciliationReport,
    *,
    connection: Connection | None = None,
    db_name: str | None = None,
) -> bool:
    """Validate all 6 tables, columns, nullability, indexes, unique constraints, and FKs."""
    dialect_name = inspector.dialect.name
    if connection is not None and db_name is not None:
        existing_tables = _list_existing_tables(connection, db_name)
    else:
        existing_tables = {name.lower() for name in inspector.get_table_names()}
    schema_arg = db_name if dialect_name in {"mysql", "mariadb"} and db_name else None
    ok = True

    for table_name in TABLE_ORDER:
        expected_table = Base.metadata.tables[table_name]
        if table_name.lower() not in existing_tables:
            report.conflicts.append(f"Missing required table '{table_name}'.")
            ok = False
            continue

        actual_cols = {
            col["name"]: col
            for col in inspector.get_columns(table_name, schema=schema_arg)
        }
        for exp_col in expected_table.columns:
            if exp_col.name not in actual_cols:
                report.conflicts.append(
                    f"Table '{table_name}' is missing column '{exp_col.name}'."
                )
                ok = False
                continue
            act_col = actual_cols[exp_col.name]
            if not _types_compatible(exp_col.type, act_col["type"], dialect_name):
                report.conflicts.append(
                    f"Column '{table_name}.{exp_col.name}' type mismatch: "
                    f"expected {_normalize_type(exp_col.type)}, found {_normalize_type(act_col['type'])}."
                )
                ok = False
            if not (dialect_name == "sqlite" and exp_col.primary_key):
                if bool(act_col.get("nullable")) != bool(exp_col.nullable):
                    report.conflicts.append(
                        f"Column '{table_name}.{exp_col.name}' nullability mismatch: "
                        f"expected nullable={exp_col.nullable}, found nullable={act_col.get('nullable')}."
                    )
                    ok = False

        idx_names, idx_cols, unique_cols = _existing_index_columns(
            inspector, table_name, schema=schema_arg
        )
        for exp_idx in expected_table.indexes:
            cols_tuple = tuple(c.name for c in exp_idx.columns)
            if exp_idx.name not in idx_names and cols_tuple not in idx_cols:
                report.conflicts.append(
                    f"Table '{table_name}' is missing index '{exp_idx.name}' on {list(cols_tuple)}."
                )
                ok = False

        for const in expected_table.constraints:
            if isinstance(const, sa.UniqueConstraint):
                cols_tuple = tuple(c.name for c in const.columns)
                if cols_tuple not in unique_cols:
                    report.conflicts.append(
                        f"Table '{table_name}' is missing unique constraint on {list(cols_tuple)}."
                    )
                    ok = False

        fk_sigs = _existing_fk_signatures(inspector, table_name, schema=schema_arg)
        for const in expected_table.constraints:
            if isinstance(const, sa.ForeignKeyConstraint):
                sig = (
                    tuple(c.name for c in const.columns),
                    const.elements[0].column.table.name,
                    tuple(e.column.name for e in const.elements),
                )
                if sig not in fk_sigs:
                    report.conflicts.append(
                        f"Table '{table_name}' is missing foreign key {sig[0]} -> {sig[1]}{sig[2]}."
                    )
                    ok = False

    report.schema_verified = ok
    return ok


def _verify_target_database(connection: Connection, mode: str, confirm_database: str | None) -> str:
    dialect = connection.dialect.name
    if dialect == "sqlite":
        db_name = confirm_database or "sqlite"
    else:
        db_name = connection.execute(text("SELECT DATABASE()")).scalar_one_or_none() or ""

    if mode == "production":
        if db_name != PRODUCTION_DATABASE_NAME:
            raise RuntimeError(
                f"Refusing production reconciliation: active database is {db_name!r}, "
                f"expected {PRODUCTION_DATABASE_NAME!r}."
            )
    return db_name


def _inspect_check_constraint_mode(connection: Connection) -> tuple[bool, str]:
    """Return whether DB-level CHECK constraints are enabled and a human-readable status."""
    if connection.dialect.name not in {"mysql", "mariadb"}:
        return True, "sqlite_native"
    try:
        raw = connection.execute(
            text("SELECT @@GLOBAL.tidb_enable_check_constraint")
        ).scalar_one_or_none()
    except Exception:
        return False, "disabled_or_unverified (TiDB CHECK constraints not verified)"
    if str(raw).strip().upper() in {"1", "ON", "TRUE"}:
        return True, "enabled (tidb_enable_check_constraint=ON)"
    return False, "disabled (tidb_enable_check_constraint=0)"


def reconcile_schema(
    target_engine: Engine,
    *,
    mode: str = "production",
    apply: bool = False,
    confirm_database: str | None = None,
    acknowledge_app_check_constraints: bool = False,
) -> ReconciliationReport:
    """Inspect and optionally reconcile missing schema objects idempotently."""
    if apply and mode == "production" and confirm_database != PRODUCTION_DATABASE_NAME:
        raise RuntimeError(
            f"Applying production changes requires --confirm-database {PRODUCTION_DATABASE_NAME}."
        )

    with target_engine.connect() as connection:
        db_name = _verify_target_database(connection, mode, confirm_database)
        report = ReconciliationReport(database_name=db_name, dry_run=not apply)
        check_enabled, check_status = _inspect_check_constraint_mode(connection)
        report.check_constraints_enforced = check_status
        if not check_enabled:
            report.limitations.append(
                "TiDB CHECK constraints are disabled (tidb_enable_check_constraint=0); "
                "database-level CHECK constraint parity is NOT enforced."
            )
            report.limitations.append(
                "CHECK constraints for customers, campaigns, campaign_customers, "
                "predictions, and contact_logs rely on application-level validation."
            )
            if apply and mode == "production" and not acknowledge_app_check_constraints:
                report.conflicts.append(
                    "Refusing production apply while TiDB CHECK constraints are disabled "
                    "without --acknowledge-app-check-constraints."
                )
                report.alembic_status = "aborted_check_constraint_ack_required"
                return report
        existing_tables = _list_existing_tables(connection, db_name)
        dialect_name = connection.dialect.name
        schema_arg = db_name if dialect_name in {"mysql", "mariadb"} else None

        ddl_metadata = _build_ddl_metadata(dialect_name) if apply else None
        for table_name in TABLE_ORDER:
            # Re-check existence directly against the active database before each CREATE TABLE.
            if _table_exists(connection, table_name, db_name):
                continue
            report.missing_tables.append(table_name)
            if apply and ddl_metadata is not None:
                ddl_metadata.tables[table_name].create(bind=connection, checkfirst=False)
                report.created_tables.append(table_name)

        # Refresh inspector and clear @reflection.cache after any DDL.
        inspector = _fresh_inspector(connection)
        existing_tables = _list_existing_tables(connection, db_name)

        if "campaign_customers" in existing_tables:
            cc_cols = {
                c["name"]
                for c in inspector.get_columns("campaign_customers", schema=schema_arg)
            }
            if "assigned_to_user_id" not in cc_cols:
                if apply:
                    col_type = "INT UNSIGNED NULL" if dialect_name in {"mysql", "mariadb"} else "INTEGER NULL"
                    connection.execute(
                        text(f"ALTER TABLE campaign_customers ADD COLUMN assigned_to_user_id {col_type}")
                    )
                    report.added_columns.append("campaign_customers.assigned_to_user_id")
                else:
                    report.conflicts.append(
                        "Dry-run: 'campaign_customers' is missing 'assigned_to_user_id' (20261129_01)."
                    )

            inspector = _fresh_inspector(connection)
            idx_names, idx_cols, _ = _existing_index_columns(
                inspector, "campaign_customers", schema=schema_arg
            )
            if (
                "ix_campaign_customers_assigned_to_user_id" not in idx_names
                and ("assigned_to_user_id",) not in idx_cols
            ):
                if apply:
                    connection.execute(
                        text(
                            "CREATE INDEX ix_campaign_customers_assigned_to_user_id "
                            "ON campaign_customers (assigned_to_user_id)"
                        )
                    )
                    report.added_indexes.append("ix_campaign_customers_assigned_to_user_id")
                else:
                    report.conflicts.append(
                        "Dry-run: 'campaign_customers' is missing index 'ix_campaign_customers_assigned_to_user_id'."
                    )

            fk_sigs = _existing_fk_signatures(
                inspector, "campaign_customers", schema=schema_arg
            )
            if (("assigned_to_user_id",), "users", ("user_id",)) not in fk_sigs:
                if apply and dialect_name in {"mysql", "mariadb"}:
                    connection.execute(
                        text(
                            "ALTER TABLE campaign_customers "
                            "ADD CONSTRAINT fk_campaign_customers_assigned_to_user "
                            "FOREIGN KEY (assigned_to_user_id) REFERENCES users (user_id) "
                            "ON DELETE SET NULL ON UPDATE CASCADE"
                        )
                    )
                    report.added_foreign_keys.append("fk_campaign_customers_assigned_to_user")

        # Validate complete schema before touching alembic_version
        inspector = _fresh_inspector(connection)
        if not apply and report.missing_tables:
            report.schema_verified = False
            report.alembic_status = "dry_run_pending_tables"
            return report

        if not validate_existing_schema(
            inspector, report, connection=connection, db_name=db_name
        ):
            report.alembic_status = "aborted_schema_conflicts"
            return report

        # Structural schema is verified against models.py; check/record alembic_version safely.
        existing_tables = _list_existing_tables(connection, db_name)
        if "alembic_version" in existing_tables:
            revs = [
                r[0]
                for r in connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).fetchall()
            ]
            if revs == [TARGET_ALEMBIC_REVISION]:
                report.alembic_status = "already_at_head"
            elif not revs and apply:
                connection.execute(
                    text("INSERT INTO alembic_version (version_num) VALUES (:rev)"),
                    {"rev": TARGET_ALEMBIC_REVISION},
                )
                report.alembic_recorded = True
                report.alembic_status = "recorded_head"
            elif revs and revs != [TARGET_ALEMBIC_REVISION]:
                report.conflicts.append(
                    f"Existing alembic_version {revs!r} does not match {TARGET_ALEMBIC_REVISION!r}; refusing to overwrite."
                )
                report.alembic_status = "unverified_revision_conflict"
            else:
                report.alembic_status = "dry_run_alembic_empty"
        else:
            if apply:
                connection.execute(
                    text(
                        "CREATE TABLE alembic_version ("
                        "version_num VARCHAR(32) NOT NULL, "
                        "PRIMARY KEY (version_num))"
                    )
                )
                connection.execute(
                    text("INSERT INTO alembic_version (version_num) VALUES (:rev)"),
                    {"rev": TARGET_ALEMBIC_REVISION},
                )
                report.alembic_recorded = True
                report.alembic_status = "recorded_head"
            else:
                report.alembic_status = "dry_run_missing_alembic_version"

        if apply:
            connection.commit()

        return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent BankingAI production schema reconciliation tool."
    )
    parser.add_argument(
        "--mode",
        choices=("production", "isolated"),
        default="production",
        help="Target mode. 'production' enforces SELECT DATABASE() == 'bankingai_prod'.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply missing additive schema changes. Omit for read-only dry-run.",
    )
    parser.add_argument(
        "--confirm-database",
        default=None,
        help="Explicit database name confirmation required when --apply is set.",
    )
    parser.add_argument(
        "--acknowledge-app-check-constraints",
        action="store_true",
        help=(
            "Explicitly acknowledge that TiDB CHECK constraints are disabled and "
            "enforced at the application layer before stamping 20261129_01 in production."
        ),
    )
    args = parser.parse_args(argv)

    report = reconcile_schema(
        default_engine,
        mode=args.mode,
        apply=args.apply,
        confirm_database=args.confirm_database,
        acknowledge_app_check_constraints=args.acknowledge_app_check_constraints,
    )

    print(f"Database: {report.database_name}")
    print(f"Mode: {'DRY-RUN' if report.dry_run else 'APPLY'}")
    print(f"Missing tables: {report.missing_tables or 'none'}")
    print(f"Created tables: {report.created_tables or 'none'}")
    print(f"Added columns: {report.added_columns or 'none'}")
    print(f"Added indexes: {report.added_indexes or 'none'}")
    print(f"Added foreign keys: {report.added_foreign_keys or 'none'}")
    print(f"CHECK constraints: {report.check_constraints_enforced}")
    print(f"Schema verified: {report.schema_verified}")
    print(f"Alembic status: {report.alembic_status}")
    if report.limitations:
        print("Limitations:")
        for item in report.limitations:
            print(f"  - {item}")
    if report.conflicts:
        print("Conflicts / Issues:")
        for item in report.conflicts:
            print(f"  - {item}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
