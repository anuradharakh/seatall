"""Alembic environment for the events service: schema `events`, own version table."""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool, text

from app.config import SCHEMA, get_url

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)  # keep the service's own loggers alive


def _url() -> str:
    # Tests point Alembic at another database with ALEMBIC_EVENTS_URL.
    return os.getenv("ALEMBIC_EVENTS_URL") or get_url("EVENTS_DATABASE_URL")


def run_migrations_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        connection.execute(text(f"SET search_path TO {SCHEMA}, public"))
        connection.commit()
        context.configure(
            connection=connection,
            target_metadata=None,
            version_table_schema=SCHEMA,
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
