"""Shared column helpers for the SeatAll models (docs/DATA_MODEL.md, Conventions)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, func, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Text

TS = DateTime(timezone=True)
TEXT_ARRAY = ARRAY(Text)


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def created_at() -> Mapped[datetime]:
    return mapped_column(TS, nullable=False, server_default=func.now())


def updated_at() -> Mapped[datetime]:
    return mapped_column(TS, nullable=False, server_default=func.now(), onupdate=func.now())


def empty_array():
    """Server default for NOT NULL text[] columns."""
    return text("'{}'::text[]")


def enum_check(column: str, values: list[str], name: str | None = None) -> CheckConstraint:
    """CHECK (column IN (...)) — enumerations are text + CHECK (DATA_MODEL.md)."""
    quoted = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({quoted})", name=name or f"{column}_valid")


def array_subset_check(column: str, values: list[str], name: str | None = None) -> CheckConstraint:
    """CHECK (column <@ ARRAY[...]) — every element must be an allowed value (NULL allowed)."""
    quoted = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(
        f"{column} IS NULL OR {column} <@ ARRAY[{quoted}]::text[]",
        name=name or f"{column}_values_valid",
    )
