from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, engine_from_config, pool, text

from backend import models  # noqa: F401 - register all ORM tables with Base.metadata
from backend.database import Base, TEST_DATABASE_NAME, engine, validate_test_database_url


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _migration_target() -> str:
    target = os.getenv("BANKINGAI_DB_TARGET", "application").strip().lower()
    if target not in {"application", "test"}:
        raise RuntimeError("BANKINGAI_DB_TARGET must be 'application' or 'test'.")
    return target


def _target_engine():
    if _migration_target() == "test":
        return create_engine(validate_test_database_url(), pool_pre_ping=True)
    return engine


def _verify_test_database(connection) -> None:
    selected_database = connection.execute(text("SELECT DATABASE()")).scalar_one_or_none()
    if selected_database != TEST_DATABASE_NAME:
        raise RuntimeError("Test migration target is not the configured isolated test database; aborting.")


def run_migrations_offline() -> None:
    """Run migrations without creating a database connection."""
    target_engine = _target_engine()
    context.configure(
        url=target_engine.url.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations using the existing SQLAlchemy engine."""
    target_engine = _target_engine()
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = target_engine.url.render_as_string(
        hide_password=False
    )

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        if _migration_target() == "test":
            _verify_test_database(connection)
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
