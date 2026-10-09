"""groups: add aliases, make norms structured (jsonb).

Revision ID: 0002_group_aliases_norms
Revises: 0001_initial
Create Date: 2026-10-09

The group-resolution logic matches groups by alias ("wine night") and the plan
profile reads norms as structured defaults (budget_tier, home_area, vibe, split).
norms text[] -> jsonb: existing values are not convertible, so the column is
recreated (only seed data exists; re-run `make seed`).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_group_aliases_norms"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("groups", sa.Column("aliases", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False))
    op.drop_column("groups", "norms")
    op.add_column("groups", sa.Column("norms", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False))


def downgrade() -> None:
    op.drop_column("groups", "norms")
    op.add_column("groups", sa.Column("norms", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False))
    op.drop_column("groups", "aliases")
