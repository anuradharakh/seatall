"""conversation_reads: how far each person has read each chat (unread counts).

Revision ID: 0008_conversation_reads
Revises: 0007_weather_trigger
Create Date: 2026-10-29

UX refresh B1: the Messages icon and the chat list show WhatsApp-style unread counts. One row per (conversation,
person) holds the newest message id they have read; a missing row means nothing read yet. The row is private to
that person (not a read receipt, CV-12). Existing chats start read (decided 2026-10-29): every current member of
every chat that has messages gets a row at its newest message, so only messages from now on count.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0008_conversation_reads"
down_revision: Union[str, None] = "0007_weather_trigger"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "conversation_reads",
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("last_read_message_id", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("conversation_id", "user_id", name=op.f("pk_conversation_reads")),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"],
                                name=op.f("fk_conversation_reads_conversation_id_conversations"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_conversation_reads_user_id_users"),
                                ondelete="CASCADE"),
    )
    # Who can read each chat today (app/chat/service.can_access), each at the chat's newest message.
    op.execute("""
        INSERT INTO conversation_reads (conversation_id, user_id, last_read_message_id)
        SELECT who.conversation_id, who.user_id, newest.id
        FROM (
            SELECT c.id AS conversation_id, c.owner_user_id AS user_id FROM conversations c WHERE c.kind = 'assistant'
            UNION
            SELECT c.id, gm.user_id FROM conversations c
              JOIN group_members gm ON gm.group_id = c.group_id AND gm.status = 'active' WHERE c.kind = 'group'
            UNION
            SELECT c.id, pp.user_id FROM conversations c
              JOIN plan_participants pp ON pp.plan_id = c.plan_id AND pp.user_id IS NOT NULL WHERE c.kind = 'plan'
        ) who
        JOIN LATERAL (SELECT max(m.id) AS id FROM messages m WHERE m.conversation_id = who.conversation_id) newest
          ON newest.id IS NOT NULL
    """)


def downgrade() -> None:
    op.drop_table("conversation_reads")
