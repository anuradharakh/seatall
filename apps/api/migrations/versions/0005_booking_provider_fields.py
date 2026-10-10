"""bookings: what the provider said, and when we last asked.

Revision ID: 0005_booking_provider_fields
Revises: 0004_pending_actions
Create Date: 2026-10-10

The booking service now keeps its own durable data (schema `booking`), so a SeatAll booking is a
reference plus a snapshot of what the person was shown. These columns record the sitting's end, when
it was confirmed or cancelled, the fee actually charged, the provider's last known status and when
SeatAll last read it (so a venue-side cancellation can be noticed). `deposit_required` (a yes/no that
could not say how much) becomes `deposit_cents`. See docs/BOOKING_SERVICE_DATA_MODEL.md section 9.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_booking_provider_fields"
down_revision: Union[str, None] = "0004_pending_actions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("bookings", sa.Column("end_at", TS, nullable=True))
    op.add_column("bookings", sa.Column("confirmed_at", TS, nullable=True))
    op.add_column("bookings", sa.Column("cancelled_at", TS, nullable=True))
    op.add_column("bookings", sa.Column("cancellation_fee_cents", sa.Integer(), nullable=True))
    op.add_column("bookings", sa.Column("currency", sa.CHAR(3), server_default=sa.text("'USD'"), nullable=False))
    op.add_column("bookings", sa.Column("deposit_cents", sa.Integer(), nullable=True))
    op.add_column("bookings", sa.Column("provider_slot_id", sa.Text(), nullable=True))
    op.add_column("bookings", sa.Column("provider_status", sa.Text(), nullable=True))
    op.add_column("bookings", sa.Column("last_synced_at", TS, nullable=True))
    op.add_column("bookings", sa.Column("special_requests", sa.Text(), nullable=True))
    op.create_check_constraint(op.f("ck_bookings_cancellation_fee_nonnegative"), "bookings",
                               "cancellation_fee_cents >= 0")
    op.create_check_constraint(op.f("ck_bookings_deposit_nonnegative"), "bookings", "deposit_cents >= 0")
    op.create_check_constraint(op.f("ck_bookings_provider_status_valid"), "bookings",
                               "provider_status IN ('confirmed', 'cancelled')")
    op.create_check_constraint(op.f("ck_bookings_special_requests_length"), "bookings",
                               "char_length(special_requests) <= 500")
    # Existing rows: what we can know without asking the provider.
    op.execute("UPDATE bookings SET confirmed_at = created_at WHERE status IN ('confirmed', 'cancelled')")
    op.execute("UPDATE bookings SET provider_status = status WHERE status IN ('confirmed', 'cancelled')")
    op.drop_column("bookings", "deposit_required")


def downgrade() -> None:
    op.add_column("bookings", sa.Column("deposit_required", sa.Boolean(), nullable=True))
    op.execute("UPDATE bookings SET deposit_required = (deposit_cents > 0) WHERE deposit_cents IS NOT NULL")
    for name in ("special_requests_length", "provider_status_valid", "deposit_nonnegative", "cancellation_fee_nonnegative"):
        op.drop_constraint(op.f(f"ck_bookings_{name}"), "bookings", type_="check")
    for column in ("special_requests", "last_synced_at", "provider_status", "provider_slot_id", "deposit_cents",
                   "currency", "cancellation_fee_cents", "cancelled_at", "confirmed_at", "end_at"):
        op.drop_column("bookings", column)
