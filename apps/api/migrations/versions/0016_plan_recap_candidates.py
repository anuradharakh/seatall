"""plan_recap_candidates: the pictures drawn when someone compares the ways of drawing the friends, until one is picked.

Revision ID: 0016_plan_recap_candidates
Revises: 0015_plan_recap_videos
Create Date: 2026-12-05

We store no gender, so the card can draw the friends gender-neutral (default) or the original way (the model decides). To choose, someone
asks to compare: both pictures are drawn and kept here, up to one per way per plan, side by side in the app; picking one makes it the
plan's card (replacing the current one and its clip) and deletes these. Nothing existing changes.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016_plan_recap_candidates"
down_revision: Union[str, None] = "0015_plan_recap_videos"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "plan_recap_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("characters", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("caption", sa.Text(), nullable=False),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column("image_mime", sa.Text(), nullable=False),
        sa.Column("image_model", sa.Text(), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("characters IN ('neutral', 'original')", name=op.f("ck_plan_recap_candidates_characters_valid")),
        sa.CheckConstraint("kind IN ('preview', 'recap')", name=op.f("ck_plan_recap_candidates_kind_valid")),
        sa.CheckConstraint("char_length(caption) BETWEEN 1 AND 300", name=op.f("ck_plan_recap_candidates_caption_length")),
        sa.CheckConstraint("octet_length(image) BETWEEN 1 AND 3145728", name=op.f("ck_plan_recap_candidates_image_size")),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"], name=op.f("fk_plan_recap_candidates_plan_id_plans"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_plan_recap_candidates_created_by_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_recap_candidates")),
        sa.UniqueConstraint("plan_id", "characters", name=op.f("uq_plan_recap_candidates_plan_id_characters")),
    )
    op.create_index(op.f("ix_plan_recap_candidates_plan_id"), "plan_recap_candidates", ["plan_id"])


def downgrade() -> None:
    op.drop_table("plan_recap_candidates")
