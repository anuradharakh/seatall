"""Engine and session factory.

The same code talks to local Docker Postgres and to Cloud SQL; only
DATABASE_URL changes (see apps/api/.env.example).
"""

import os
from contextlib import contextmanager
from functools import lru_cache
from typing import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.env import load_env

load_env()


def get_database_url() -> str:
    """Read DATABASE_URL and make sure SQLAlchemy uses the psycopg 3 driver."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. For local development add "
            "DATABASE_URL=postgresql+psycopg://seatall:seatall@localhost:5432/seatall "
            "to apps/api/.env (copy apps/api/.env.example) and start Postgres with `make db-up`."
        )
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """One pooled engine per process.

    pool_pre_ping drops dead connections (e.g. after Cloud SQL restarts) before use.
    """
    return create_engine(
        get_database_url(),
        pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "5")),
        pool_pre_ping=True,
        pool_recycle=1800,
        future=True,
    )


@lru_cache(maxsize=1)
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False, future=True)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope: commit on success, roll back on any error."""
    session = _session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
