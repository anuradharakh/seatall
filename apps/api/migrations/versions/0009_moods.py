"""moods: saved mood boards (pictures, vibes, a few words of context).

Revision ID: 0009_moods
Revises: 0008_conversation_reads
Create Date: 2026-10-30

UX refresh B5 (decided 2026-10-30): someone picks inspiration pictures bundled with the app, each carrying one of
our vibe words, and can add context. A saved mood keeps the picture keys (not URLs), the vibes and the context, is
private to its owner, and only shapes a request to SeatAll: it never searches by itself. Nothing existing changes.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0009_moods"
down_revision: Union[str, None] = "0008_conversation_reads"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "moods",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("pictures", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("vibes", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("context", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_moods")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_moods_user_id_users"), ondelete="CASCADE"),
        sa.CheckConstraint("char_length(title) BETWEEN 1 AND 60", name=op.f("ck_moods_title_length")),
        sa.CheckConstraint("context IS NULL OR char_length(context) <= 200", name=op.f("ck_moods_context_length")),
        sa.CheckConstraint("cardinality(pictures) BETWEEN 1 AND 12", name=op.f("ck_moods_pictures_count")),
        sa.CheckConstraint("cardinality(vibes) <= 5", name=op.f("ck_moods_vibes_count")),
    )
    op.create_index("ix_moods_user_id_created_at", "moods", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_moods_user_id_created_at", table_name="moods")
    op.drop_table("moods")
