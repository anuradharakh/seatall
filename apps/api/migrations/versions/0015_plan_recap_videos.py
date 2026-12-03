"""plan_recap_videos: the short clip made from a card's picture, started and finished in two steps.

Revision ID: 0015_plan_recap_videos
Revises: 0014_recap_kind
Create Date: 2026-12-02

Asking for the clip starts a Veo job and keeps its name (status 'making'); every status check asks Veo and, when the job is done,
keeps the clip as bytes (status 'ready') or the reason it failed. Nothing has to run after a reply, so it works on Cloud Run.
One clip per card (unique recap_id); it goes with the card (cascade). Nothing existing changes.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015_plan_recap_videos"
down_revision: Union[str, None] = "0014_recap_kind"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "plan_recap_videos",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("recap_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'making'"), nullable=False),
        sa.Column("operation", sa.Text(), nullable=True),
        sa.Column("video", sa.LargeBinary(), nullable=True),
        sa.Column("video_mime", sa.Text(), nullable=True),
        sa.Column("video_model", sa.Text(), nullable=False),
        sa.Column("seconds", sa.SmallInteger(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('making', 'ready', 'failed')", name=op.f("ck_plan_recap_videos_status_valid")),
        sa.CheckConstraint("(status = 'ready') = (video IS NOT NULL)", name=op.f("ck_plan_recap_videos_ready_has_video")),
        sa.CheckConstraint("video IS NULL OR octet_length(video) <= 10485760", name=op.f("ck_plan_recap_videos_video_size")),
        sa.ForeignKeyConstraint(["recap_id"], ["plan_recaps.id"], name=op.f("fk_plan_recap_videos_recap_id_plan_recaps"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], name=op.f("fk_plan_recap_videos_requested_by_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_recap_videos")),
        sa.UniqueConstraint("recap_id", name=op.f("uq_plan_recap_videos_recap_id")),
    )


def downgrade() -> None:
    op.drop_table("plan_recap_videos")
