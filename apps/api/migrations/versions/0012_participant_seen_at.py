"""plan_participants.seen_at: when this person first opened the plan (the Plans tab's Invitations, decided 2026-11-02).

Revision ID: 0012_participant_seen_at
Revises: 0011_usual_times_per_day
Create Date: 2026-11-02

A plan someone else put you in is an invitation until you open it: its plan screen, its plan chat, or the group chat it
was started in. Then it is a draft until it is decided (booked, or an event picked with a time). Answering (going /
can't make it) happens in the chat and on the plan screen, not on the Plans tab. Existing rows: the organizer and
anyone who has already answered count as having seen it (their created_at / responded_at); pending people stay unseen.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0012_participant_seen_at"
down_revision: Union[str, None] = "0011_usual_times_per_day"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("plan_participants", sa.Column("seen_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.execute("UPDATE plan_participants SET seen_at = COALESCE(responded_at, created_at)"
               " WHERE is_organizer OR response_status <> 'pending'")


def downgrade() -> None:
    op.drop_column("plan_participants", "seen_at")
