
import os

from logging.config import fileConfig

from sqlalchemy import create_engine
from sqlalchemy import pool

from alembic import context

from db import Base


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# Connect Alembic to our SQLAlchemy models.
target_metadata = Base.metadata


def get_migration_url() -> str:
    """Require an explicitly selected migration database."""

    url = os.environ.get("MIGRATION_DATABASE_URL")

    if not url or not url.strip():
        raise RuntimeError(
            "MIGRATION_DATABASE_URL must be explicitly configured."
        )

    url = url.strip()

    # Normalize PostgreSQL URLs for psycopg.
    if url.startswith("postgres://"):
        url = url.replace(
            "postgres://",
            "postgresql+psycopg://",
            1
        )

    elif url.startswith("postgresql://"):
        url = url.replace(
            "postgresql://",
            "postgresql+psycopg://",
            1
        )

    return url


def run_migrations_offline() -> None:
    """Generate migration SQL without connecting to the database."""

    context.configure(
        url=get_migration_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Execute migrations against the selected database."""

    connectable = create_engine(
        get_migration_url(),
        poolclass=pool.NullPool,
    )

    try:
        with connectable.connect() as connection:

            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                compare_server_default=True,
            )

            with context.begin_transaction():
                context.run_migrations()

    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
