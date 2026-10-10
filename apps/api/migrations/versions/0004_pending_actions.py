"""pending_actions: a proposed action waiting for the person's own "yes".

Revision ID: 0004_pending_actions
Revises: 0003_plan_thread_id
Create Date: 2026-10-10

Booking, cancelling and similar actions used to be confirmed by a flag the model set itself. The
agent now has to propose the action first (this table holds the proposal: what exactly, for whom,
until when) and the server executes it only when the same person confirms in a later message.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_pending_actions"
down_revision: Union[str, None] = "0003_plan_thread_id"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

KINDS = ("book", "cancel_booking", "cancel_plan", "reschedule", "hand_off")
STATUSES = ("pending", "confirmed", "superseded")


def upgrade() -> None:
    op.create_table(
        "pending_actions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pending_actions")),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"], name=op.f("fk_pending_actions_plan_id_plans"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_pending_actions_user_id_users"), ondelete="CASCADE"),
        sa.CheckConstraint("kind IN (" + ", ".join(f"'{k}'" for k in KINDS) + ")", name=op.f("ck_pending_actions_kind")),
        sa.CheckConstraint("status IN (" + ", ".join(f"'{s}'" for s in STATUSES) + ")", name=op.f("ck_pending_actions_status")),
    )
    op.create_index("ix_pending_actions_lookup", "pending_actions", ["plan_id", "user_id", "kind", "status"])


def downgrade() -> None:
    op.drop_index("ix_pending_actions_lookup", table_name="pending_actions")
    op.drop_table("pending_actions")
