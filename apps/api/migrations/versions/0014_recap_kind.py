"""plan_recaps.kind: a card can be a preview (a booked plan still to come) or a recap (after the day).

Revision ID: 0014_recap_kind
Revises: 0013_plan_recaps
Create Date: 2026-12-02

The recap card was only for past plans. A booked plan that is still to come now gets a preview card too, drawn as friends looking
forward to the night. Still one card per plan: after the day the recap replaces the preview. Existing rows are recaps.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0014_recap_kind"
down_revision: Union[str, None] = "0013_plan_recaps"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("plan_recaps", sa.Column("kind", sa.Text(), server_default=sa.text("'recap'"), nullable=False))
    op.create_check_constraint(op.f("ck_plan_recaps_kind_valid"), "plan_recaps", "kind IN ('preview', 'recap')")


def downgrade() -> None:
    op.execute("DELETE FROM plan_recaps WHERE kind = 'preview'")
    op.drop_constraint(op.f("ck_plan_recaps_kind_valid"), "plan_recaps", type_="check")
    op.drop_column("plan_recaps", "kind")
