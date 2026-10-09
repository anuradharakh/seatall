"""plans: add thread_id (the chat a plan was made in).

Revision ID: 0003_plan_thread_id
Revises: 0002_group_aliases_norms
Create Date: 2026-10-09

The agent's short-term memory (LangGraph thread_id) stays the conversation id the
client sends. The plan remembers that id so a chat finds its current plan again
after an API restart (tools read and write the plan by thread).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_plan_thread_id"
down_revision: Union[str, None] = "0002_group_aliases_norms"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("plans", sa.Column("thread_id", sa.Text(), nullable=True))
    op.create_index("ix_plans_thread_id_status", "plans", ["thread_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_plans_thread_id_status", table_name="plans")
    op.drop_column("plans", "thread_id")
