"""One pooled SQLAlchemy engine per process, for the luma_app role."""

import os
from functools import lru_cache

from sqlalchemy import Engine, create_engine

from app.config import get_url


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Small pool: the service shares one small Cloud SQL instance with SeatAll.

    Sessions run in UTC so timestamps come back as UTC whatever the server's setting.
    """
    return create_engine(
        get_url("LUMA_DATABASE_URL"),
        pool_size=int(os.getenv("LUMA_DB_POOL_SIZE", "2")),
        max_overflow=int(os.getenv("LUMA_DB_MAX_OVERFLOW", "2")),
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"options": "-c timezone=UTC"},
    )
