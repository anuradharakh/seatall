"""agent_triggers: plan events the agent spoke up about without being asked.

Revision ID: 0006_agent_triggers
Revises: 0005_booking_provider_fields
Create Date: 2026-10-12

The agent used to speak only when mentioned. A background job (scripts/run_agent_triggers.py) now
watches open plans for events the group should hear about (everyone answered, a vote tie, a clear
winner, someone silent for a day, the outing is close and still unsettled) and posts one agent
message. Each row is one such message: the unique (plan, kind, fingerprint) key makes a given state
fire at most once, and the rows give the per-plan cap and the cooldown. See docs/DATA_MODEL.md.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0006_agent_triggers"
down_revision: Union[str, None] = "0005_booking_provider_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

KINDS = ("all_responded", "vote_tie", "vote_winner", "pending_too_long", "start_approaching")


def upgrade() -> None:
    op.create_table(
        "agent_triggers",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("fired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_triggers")),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"], name=op.f("fk_agent_triggers_plan_id_plans"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"], name=op.f("fk_agent_triggers_message_id_messages"),
                                ondelete="SET NULL"),
        sa.CheckConstraint("kind IN (" + ", ".join(f"'{k}'" for k in KINDS) + ")", name=op.f("ck_agent_triggers_kind")),
        sa.UniqueConstraint("plan_id", "kind", "fingerprint", name="uq_agent_triggers_plan_kind_fingerprint"),
    )
    op.create_index("ix_agent_triggers_plan_fired", "agent_triggers", ["plan_id", "fired_at"])


def downgrade() -> None:
    op.drop_index("ix_agent_triggers_plan_fired", table_name="agent_triggers")
    op.drop_table("agent_triggers")
