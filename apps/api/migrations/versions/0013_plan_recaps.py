"""plan_recaps: the funny card SeatAll shares after an outing; messages.card_type gains 'recap'.

Revision ID: 0013_plan_recaps
Revises: 0012_participant_seen_at
Create Date: 2026-12-02

One row per plan (unique plan_id): a short caption and one cartoon picture, kept as bytes in Postgres (a few hundred KB;
checked at 3 MB). A second request for the same plan returns this row instead of paying for another picture. The group
chat shows it as a message card of the new type 'recap'. Nothing existing changes.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_plan_recaps"
down_revision: Union[str, None] = "0012_participant_seen_at"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CONSTRAINT = "ck_messages_card_type_valid"      # op.f: already the full name, the naming convention must not add its prefix again
OLD = "card_type IN ('options', 'vote', 'rsvp', 'suggestion', 'booking', 'availability')"
NEW = "card_type IN ('options', 'vote', 'rsvp', 'suggestion', 'booking', 'availability', 'recap')"


def upgrade() -> None:
    op.create_table(
        "plan_recaps",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("caption", sa.Text(), nullable=False),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column("image_mime", sa.Text(), nullable=False),
        sa.Column("image_model", sa.Text(), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("char_length(caption) BETWEEN 1 AND 300", name=op.f("ck_plan_recaps_caption_length")),
        sa.CheckConstraint("octet_length(image) BETWEEN 1 AND 3145728", name=op.f("ck_plan_recaps_image_size")),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"], name=op.f("fk_plan_recaps_plan_id_plans"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_plan_recaps_created_by_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_recaps")),
        sa.UniqueConstraint("plan_id", name=op.f("uq_plan_recaps_plan_id")),
    )
    op.drop_constraint(op.f(CONSTRAINT), "messages", type_="check")
    op.create_check_constraint(op.f(CONSTRAINT), "messages", NEW)


def downgrade() -> None:
    op.execute("DELETE FROM messages WHERE card_type = 'recap'")
    op.drop_constraint(op.f(CONSTRAINT), "messages", type_="check")
    op.create_check_constraint(op.f(CONSTRAINT), "messages", OLD)
    op.drop_table("plan_recaps")
