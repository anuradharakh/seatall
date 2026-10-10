"""The booking schema: migrations, constraints, and the boundary with SeatAll's data."""

import pytest
from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.conftest import APP_URL, alembic_config

TABLES = {
    "venues", "slot_templates", "slots", "holds", "reservations",
    "charges", "idempotency_records", "reservation_events",
}


def tables(conn) -> set[str]:
    rows = conn.execute(text(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'booking' AND table_name <> 'alembic_version'"
    ))
    return {r[0] for r in rows}


def test_migration_goes_down_and_up_cleanly(booking_db):
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    with booking_db.connect() as conn:
        assert tables(conn) == set()
    command.upgrade(cfg, "head")
    with booking_db.connect() as conn:
        assert tables(conn) == TABLES
        # The version table lives in schema booking, not in SeatAll's public schema.
        versions = conn.execute(text(
            "SELECT table_schema FROM information_schema.tables WHERE table_name = 'alembic_version'"
        )).scalars().all()
        assert "booking" in versions


@pytest.fixture
def conn(booking_db):
    """A connection inside a transaction that is rolled back after each test."""
    with booking_db.connect() as connection:
        trans = connection.begin()
        yield connection
        trans.rollback()


def add_venue(conn, venue_id="venue_1", **overrides):
    values = {"venue_id": venue_id, "google_place_id": f"gp_{venue_id}", "name": "N", "address": "A", **overrides}
    cols = ", ".join(values)
    params = ", ".join(f":{k}" for k in values)
    conn.execute(text(f"INSERT INTO booking.venues ({cols}) VALUES ({params})"), values)
    return venue_id


def add_slot(conn, slot_id="slot_1", venue_id="venue_1", **overrides):
    values = {
        "slot_id": slot_id, "venue_id": venue_id,
        "starts_at": "2030-01-01 18:00+00", "ends_at": "2030-01-01 19:30+00",
        "seating_type": "standard", "total_capacity": 10, "remaining_capacity": 10, **overrides,
    }
    cols = ", ".join(values)
    params = ", ".join(f":{k}" for k in values)
    conn.execute(text(f"INSERT INTO booking.slots ({cols}) VALUES ({params})"), values)
    return slot_id


def add_hold(conn, hold_id="hold_1", slot_id="slot_1", **overrides):
    values = {
        "hold_id": hold_id, "hold_token": f"tok_{hold_id}", "slot_id": slot_id, "user_ref": "u1",
        "party_size": 2, "expires_at": "2030-01-01 17:00+00", **overrides,
    }
    cols = ", ".join(values)
    params = ", ".join(f":{k}" for k in values)
    conn.execute(text(f"INSERT INTO booking.holds ({cols}) VALUES ({params})"), values)
    return hold_id


def add_reservation(conn, reservation_id="res_1", hold_id="hold_1", slot_id="slot_1", **overrides):
    values = {
        "reservation_id": reservation_id, "confirmation_code": f"SA-{reservation_id}", "hold_id": hold_id,
        "slot_id": slot_id, "user_ref": "u1", "guest_name": "G", "guest_email": "g@example.com",
        "party_size": 2, **overrides,
    }
    cols = ", ".join(values)
    params = ", ".join(f":{k}" for k in values)
    conn.execute(text(f"INSERT INTO booking.reservations ({cols}) VALUES ({params})"), values)
    return reservation_id


def build(conn, upto):
    """Create the parent rows needed for a test: venue, slot, hold, reservation."""
    add_venue(conn)
    if upto == "venue":
        return
    add_slot(conn)
    if upto == "slot":
        return
    add_hold(conn)
    if upto == "hold":
        return
    add_reservation(conn)


BAD_ROWS = [
    ("unknown price level", "venue", lambda c: add_venue(c, "v2", price_level="CHEAP")),
    ("max party below min", "venue", lambda c: add_venue(c, "v2", min_party_size=4, max_party_size=2)),
    ("fee without free hours", "venue", lambda c: add_venue(c, "v2", cancellation_fee_cents=2000)),
    ("duplicate google place", "venue", lambda c: add_venue(c, "v2", google_place_id="gp_venue_1")),
    ("unknown seating", "venue", lambda c: c.execute(text(
        "INSERT INTO booking.slot_templates VALUES ('venue_1','18:00','patio',10)"))),
    ("slot ends before it starts", "venue", lambda c: add_slot(c, ends_at="2030-01-01 17:00+00")),
    ("remaining above total", "venue", lambda c: add_slot(c, remaining_capacity=11)),
    ("negative remaining", "venue", lambda c: add_slot(c, remaining_capacity=-1)),
    ("duplicate slot time", "slot", lambda c: add_slot(c, "slot_2")),
    ("slot for unknown venue", "venue", lambda c: add_slot(c, venue_id="nope")),
    ("unknown hold status", "slot", lambda c: add_hold(c, status="lost")),
    ("zero party size", "slot", lambda c: add_hold(c, party_size=0)),
    ("duplicate hold token", "hold", lambda c: add_hold(c, "hold_2", hold_token="tok_hold_1")),
    ("two reservations from one hold", "reservation", lambda c: add_reservation(c, "res_2")),
    ("cancelled without who and when", "hold", lambda c: add_reservation(c, status="cancelled")),
    ("who cancelled without cancelling", "hold", lambda c: add_reservation(c, cancelled_by="guest")),
    ("unknown canceller", "hold", lambda c: add_reservation(
        c, status="cancelled", cancelled_at="2030-01-01 00:00+00", cancelled_by="bank")),
    ("special requests too long", "hold", lambda c: add_reservation(c, special_requests="x" * 501)),
    ("zero fee charge", "reservation", lambda c: c.execute(text(
        "INSERT INTO booking.charges (reservation_id, kind, amount_cents) VALUES ('res_1','late_cancellation_fee',0)"))),
    ("unknown event type", "reservation", lambda c: c.execute(text(
        "INSERT INTO booking.reservation_events (reservation_id, type, actor) VALUES ('res_1','moved','guest')"))),
    ("unknown idempotency scope", "venue", lambda c: c.execute(text(
        "INSERT INTO booking.idempotency_records VALUES ('refund','k','f','r')"))),
]


@pytest.mark.parametrize("name,upto,action", BAD_ROWS, ids=[b[0] for b in BAD_ROWS])
def test_database_rejects_bad_data(conn, name, upto, action):
    build(conn, upto)
    with pytest.raises(IntegrityError):
        action(conn)


def test_a_fee_can_be_recorded_only_once_per_reservation(conn):
    build(conn, "reservation")
    insert = text("INSERT INTO booking.charges (reservation_id, kind, amount_cents) "
                  "VALUES ('res_1','late_cancellation_fee',2000)")
    conn.execute(insert)
    with pytest.raises(IntegrityError):
        conn.execute(insert)


def test_a_good_cancelled_reservation_is_accepted(conn):
    build(conn, "hold")
    add_reservation(conn, status="cancelled", cancelled_at="2030-01-01 00:00+00", cancelled_by="venue")


# --- The boundary between the booking service and SeatAll ----------------------

def test_booking_role_cannot_use_seatalls_tables(admin_db):
    with admin_db.connect() as admin:
        admin.execute(text("DROP TABLE IF EXISTS public.bk_probe"))
        admin.execute(text("CREATE TABLE public.bk_probe (id int)"))
        try:
            engine = create_engine(APP_URL)
            with engine.connect() as booking:
                with pytest.raises(DBAPIError, match="permission denied"):
                    booking.execute(text("SELECT * FROM public.bk_probe"))
            with engine.connect() as booking:
                with pytest.raises(DBAPIError, match="permission denied"):
                    booking.execute(text("CREATE TABLE public.bk_intruder (id int)"))
            engine.dispose()
        finally:
            admin.execute(text("DROP TABLE IF EXISTS public.bk_probe"))


def test_other_roles_cannot_use_the_booking_schema(admin_db):
    with admin_db.connect() as admin:
        admin.execute(text("DROP ROLE IF EXISTS bk_probe_role"))
        admin.execute(text("CREATE ROLE bk_probe_role"))
        try:
            allowed = admin.execute(text(
                "SELECT has_schema_privilege('bk_probe_role','booking','USAGE'), "
                "has_table_privilege('bk_probe_role','booking.venues','SELECT')"
            )).one()
            assert allowed == (False, False)
        finally:
            admin.execute(text("DROP ROLE IF EXISTS bk_probe_role"))
