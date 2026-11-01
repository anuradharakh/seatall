"""Booking state in Postgres (schema `booking`).

Same public methods and results as the old in-memory store, so the HTTP API is
unchanged. Rules that keep the data correct, whatever happens concurrently:

* Capacity only changes in a transaction that has locked the slot row
  (`SELECT ... FOR UPDATE`), and only when a guarded status change actually
  moved a row, so capacity comes back exactly once per hold or reservation.
* Holds expire lazily at the start of every call. The sweep skips rows another
  transaction is already expiring (`SKIP LOCKED`), so several instances never
  fight over the same hold.
* A replayed request returns the original result: `idempotency_records` has the
  key as its primary key, so two racing requests cannot both create a row.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from uuid import NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from app.db import get_engine
from app.errors import BookingError


CHICAGO = ZoneInfo("America/Chicago")

# Google Places priceLevel names, indexed by their numeric tier.
PRICE_LEVELS = [
    "PRICE_LEVEL_FREE",
    "PRICE_LEVEL_INEXPENSIVE",
    "PRICE_LEVEL_MODERATE",
    "PRICE_LEVEL_EXPENSIVE",
    "PRICE_LEVEL_VERY_EXPENSIVE",
]
CANCELLATION_POLICY_PRICE_LEVELS = {
    "PRICE_LEVEL_EXPENSIVE",
    "PRICE_LEVEL_VERY_EXPENSIVE",
}
CANCELLATION_FEE_CENTS = 2000
FREE_CANCELLATION_HOURS = 24

# The demo's repeating service times: (local start, seating type, guests, meal). Every venue
# has dinner; brunch and lunch only where the venue serves them (see `seatings`). The daytime
# seatings sit within SeatAll's 15-minute match of the times it asks for: "brunch" 11:00,
# "lunch" 12:30, and the time picker's 10:00, 12:00 and 13:00.
SLOT_TEMPLATES = [
    (time(10, 0), "standard", 12, "brunch"),
    (time(11, 0), "standard", 16, "brunch"),
    (time(12, 0), "standard", 16, "lunch"),
    (time(12, 30), "standard", 12, "lunch"),
    (time(13, 0), "standard", 16, "lunch"),
    (time(13, 30), "standard", 12, "lunch"),
    (time(14, 0), "standard", 16, "lunch"),
    (time(14, 30), "standard", 12, "lunch"),
    (time(15, 0), "standard", 16, "lunch"),
    (time(17, 0), "standard", 12, "dinner"),
    (time(18, 30), "standard", 16, "dinner"),
    (time(20, 0), "counter", 20, "dinner"),
    (time(21, 30), "bar", 12, "dinner"),
]
# When Google doesn't say whether a place serves brunch or lunch: the share of venues (in
# percent) that get it, picked from the place ID so a venue always gets the same answer.
FALLBACK_SHARE = {"brunch": 35, "lunch": 50}

VENUE_SQL = """
    SELECT venue_id, google_place_id, name, address, timezone, min_party_size, max_party_size,
           booking_enabled, price_level, cancellation_fee_cents, free_cancellation_hours
    FROM booking.venues
"""

HOLD_SQL = """
    SELECT h.hold_id, h.hold_token, h.slot_id, s.venue_id, h.user_ref AS user_id, h.party_size,
           h.status, h.expires_at, h.created_at
    FROM booking.holds h JOIN booking.slots s ON s.slot_id = h.slot_id
"""

RESERVATION_SQL = """
    SELECT r.reservation_id, r.confirmation_code, r.hold_id, r.slot_id, s.venue_id, v.name AS venue_name,
           r.user_ref AS user_id, r.guest_name, r.guest_email, r.guest_phone, r.party_size,
           s.starts_at, s.ends_at, s.seating_type, r.special_requests, r.status, r.created_at,
           r.cancelled_at, r.cancelled_by, r.cancellation_fee_cents, r.free_cancellation_hours, r.free_cancellation_until,
           COALESCE((SELECT SUM(c.amount_cents) FROM booking.charges c
                     WHERE c.reservation_id = r.reservation_id AND c.status = 'recorded'), 0)
               AS cancellation_fee_charged_cents
    FROM booking.reservations r
    JOIN booking.slots s ON s.slot_id = r.slot_id
    JOIN booking.venues v ON v.venue_id = s.venue_id
"""


def normalize_price_level(value: str | int | None) -> str | None:
    """Map a Places priceLevel (enum name or 0-4) to its enum name; unknown values become None."""
    if isinstance(value, int):
        return PRICE_LEVELS[value] if 0 <= value < len(PRICE_LEVELS) else None
    return value if value in PRICE_LEVELS else None


def cancellation_policy_fields(price_level: str | None) -> dict:
    if price_level in CANCELLATION_POLICY_PRICE_LEVELS:
        return {
            "cancellation_fee_cents": CANCELLATION_FEE_CENTS,
            "free_cancellation_hours": FREE_CANCELLATION_HOURS,
        }
    return {"cancellation_fee_cents": None, "free_cancellation_hours": None}


def _fingerprint(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()


def seatings(place_id: str, serves_brunch: bool | None = None, serves_lunch: bool | None = None) -> list:
    """A new venue's service times as (local start, seating type, guests): dinner always, brunch
    and lunch when Google says the place serves them. When Google doesn't say (None), a fixed
    share of venues gets them, chosen from the place ID."""
    said = {"brunch": serves_brunch, "lunch": serves_lunch}

    def serves(meal: str) -> bool:
        if meal == "dinner":
            return True
        if said[meal] is not None:
            return said[meal]
        return int(_fingerprint("serves", place_id, meal)[:8], 16) % 100 < FALLBACK_SHARE[meal]

    return [(t, s, c) for t, s, c, meal in SLOT_TEMPLATES if serves(meal)]


class BookingStore:
    """Reservation state in Postgres. Every public method is one transaction."""

    def __init__(
        self,
        hold_minutes: int = 5,
        seed_days: int = 14,
        now_fn: Callable[[], datetime] | None = None,
        engine: Engine | None = None,
    ):
        if seed_days < 1:
            raise ValueError("seed_days must be at least 1")
        self.hold_minutes = hold_minutes
        self.seed_days = seed_days
        self._now_fn = now_fn
        self._engine = engine

    @property
    def engine(self) -> Engine:
        return self._engine or get_engine()

    @contextmanager
    def _tx(self):
        with self.engine.begin() as conn:
            yield conn

    def _now(self) -> datetime:
        now = self._now_fn() if self._now_fn else datetime.now(CHICAGO)
        if now.tzinfo is None:
            return now.replace(tzinfo=CHICAGO)
        return now.astimezone(CHICAGO)

    def reset(self) -> None:
        with self._tx() as conn:
            conn.execute(text(
                "TRUNCATE booking.reservation_events, booking.charges, booking.idempotency_records, "
                "booking.reservations, booking.holds, booking.slots, booking.slot_templates, booking.venues "
                "RESTART IDENTITY"
            ))

    # ── venues ───────────────────────────────────────────────────────────────

    def register_google_place(
        self, *, place_id: str, name: str, address: str,
        venue_timezone: str = "America/Chicago",
        price_level: str | int | None = None,
        serves_brunch: bool | None = None,
        serves_lunch: bool | None = None,
    ) -> dict:
        """Create demo inventory once per Place ID and keep it stocked.

        The service times are picked when the venue is created (`seatings`) and never
        change. A repeat registration never resets holds or reservations: it only adds
        the days missing from the window (today up to `seed_days` ahead) and backfills a
        price level that was unknown. A known price level never changes.
        """
        price_level = normalize_price_level(price_level)
        venue_id = f"venue_{uuid5(NAMESPACE_URL, 'google-place:' + place_id).hex}"
        policy = cancellation_policy_fields(price_level)
        now = self._now()
        with self._tx() as conn:
            created = conn.execute(text("""
                INSERT INTO booking.venues (venue_id, google_place_id, name, address, timezone, price_level,
                                            cancellation_fee_cents, free_cancellation_hours)
                VALUES (:venue_id, :place_id, :name, :address, :tz, :price_level, :fee, :hours)
                ON CONFLICT DO NOTHING
                RETURNING venue_id
            """), {"venue_id": venue_id, "place_id": place_id, "name": name, "address": address,
                   "tz": venue_timezone, "price_level": price_level,
                   "fee": policy["cancellation_fee_cents"], "hours": policy["free_cancellation_hours"]}).first()
            if created:
                conn.execute(text("""
                    INSERT INTO booking.slot_templates (venue_id, local_start, seating_type, capacity)
                    VALUES (:venue_id, :local_start, :seating_type, :capacity)
                """), [{"venue_id": venue_id, "local_start": t, "seating_type": s, "capacity": c}
                       for t, s, c in seatings(place_id, serves_brunch, serves_lunch)])
            if price_level is not None:
                conn.execute(text("""
                    UPDATE booking.venues
                    SET price_level = :price_level, cancellation_fee_cents = :fee,
                        free_cancellation_hours = :hours, updated_at = :now
                    WHERE google_place_id = :place_id AND price_level IS NULL
                """), {"price_level": price_level, "fee": policy["cancellation_fee_cents"],
                       "hours": policy["free_cancellation_hours"], "now": now, "place_id": place_id})
            venue = conn.execute(text(VENUE_SQL + " WHERE google_place_id = :p"), {"p": place_id}).mappings().one()
            self._top_up_slots(conn, dict(venue), now)
            return self._venue_record(dict(venue))

    def _top_up_slots(self, conn, venue: dict, now: datetime) -> None:
        """Add any missing slots from today (venue-local) up to `seed_days` ahead."""
        templates = conn.execute(text(
            "SELECT local_start, seating_type, capacity FROM booking.slot_templates "
            "WHERE venue_id = :v ORDER BY local_start"), {"v": venue["venue_id"]}).all()
        minutes = conn.execute(text("SELECT slot_minutes FROM booking.venues WHERE venue_id = :v"),
                               {"v": venue["venue_id"]}).scalar_one()
        venue_tz = ZoneInfo(venue["timezone"])
        first_day = now.astimezone(venue_tz).date()
        short_id = venue["venue_id"].removeprefix("venue_")
        rows = []
        for offset in range(self.seed_days):
            day = first_day + timedelta(days=offset)
            for local_start, seating_type, capacity in templates:
                starts_at = datetime.combine(day, local_start, tzinfo=venue_tz).astimezone(timezone.utc)
                rows.append({
                    "slot_id": f"slot_{short_id}_{day:%Y%m%d}_{local_start:%H%M}",
                    "venue_id": venue["venue_id"], "starts_at": starts_at,
                    "ends_at": starts_at + timedelta(minutes=minutes),
                    "seating_type": seating_type, "capacity": capacity,
                })
        conn.execute(text("""
            INSERT INTO booking.slots (slot_id, venue_id, starts_at, ends_at, seating_type,
                                       total_capacity, remaining_capacity)
            VALUES (:slot_id, :venue_id, :starts_at, :ends_at, :seating_type, :capacity, :capacity)
            ON CONFLICT DO NOTHING
        """), rows)

    @staticmethod
    def _policy(record: dict) -> dict | None:
        fee = record.get("cancellation_fee_cents")
        if fee is None:
            return None
        return {
            "fee_cents": int(fee),
            "currency": "USD",
            "free_cancellation_hours": int(record["free_cancellation_hours"]),
        }

    @staticmethod
    def _venue_record(record: dict) -> dict:
        """Return the public venue shape with the cancellation policy nested."""
        public = {
            key: value for key, value in record.items()
            if key not in ("cancellation_fee_cents", "free_cancellation_hours")
        }
        public["cancellation_policy"] = BookingStore._policy(record)
        return public

    @staticmethod
    def _venue(conn, venue_id: str) -> dict:
        row = conn.execute(text(VENUE_SQL + " WHERE venue_id = :v"), {"v": venue_id}).mappings().first()
        if not row:
            raise BookingError(404, "venue_not_found", "The venue does not exist.")
        return dict(row)

    def list_venues(self) -> list[dict]:
        with self._tx() as conn:
            rows = conn.execute(text(VENUE_SQL + " ORDER BY name, created_at, venue_id")).mappings().all()
            return [self._venue_record(dict(r)) for r in rows]

    def get_venue(self, venue_id: str) -> dict:
        with self._tx() as conn:
            return self._venue_record(self._venue(conn, venue_id))

    def find_venue_by_google_place_id(self, google_place_id: str) -> dict:
        with self._tx() as conn:
            row = conn.execute(text(VENUE_SQL + " WHERE google_place_id = :p"),
                               {"p": google_place_id}).mappings().first()
            if not row:
                raise BookingError(
                    404,
                    "venue_not_bookable",
                    "No demo booking venue is mapped to that Google Place ID.",
                )
            return self._venue_record(dict(row))

    # ── holds and capacity ───────────────────────────────────────────────────

    def expire_holds(self) -> int:
        """Expire overdue holds now; returns how many this call picked up."""
        return self._expire_holds()

    def _expire_holds(self) -> int:
        """Expire overdue holds and give their capacity back, once each."""
        now = self._now()
        with self._tx() as conn:
            overdue = conn.execute(text("""
                SELECT hold_id, slot_id, party_size FROM booking.holds
                WHERE status = 'held' AND expires_at <= :now
                ORDER BY slot_id, hold_id
                FOR UPDATE SKIP LOCKED
            """), {"now": now}).all()
            expired = 0
            by_slot: dict[str, list] = defaultdict(list)
            for hold_id, slot_id, party_size in overdue:
                by_slot[slot_id].append((hold_id, party_size))
            for slot_id, holds in by_slot.items():  # slots in ascending order: no lock cycles
                conn.execute(text("SELECT 1 FROM booking.slots WHERE slot_id = :s FOR UPDATE"), {"s": slot_id})
                for hold_id, party_size in holds:
                    moved = conn.execute(text("""
                        UPDATE booking.holds SET status = 'expired', resolved_at = :now
                        WHERE hold_id = :h AND status = 'held'
                    """), {"h": hold_id, "now": now}).rowcount
                    if moved:
                        self._restore_capacity(conn, slot_id, party_size)
                        expired += 1
            return expired

    @staticmethod
    def _restore_capacity(conn, slot_id: str, party_size: int) -> None:
        """Call only after a guarded status change moved a row, with the slot locked."""
        conn.execute(text("""
            UPDATE booking.slots
            SET remaining_capacity = LEAST(total_capacity, remaining_capacity + :n)
            WHERE slot_id = :s
        """), {"s": slot_id, "n": party_size})

    def availability(self, venue_id: str, requested_date: date, party_size: int) -> dict:
        self._expire_holds()
        now = self._now()
        with self._tx() as conn:
            venue = self._venue(conn, venue_id)
            if not venue["booking_enabled"]:
                raise BookingError(
                    409, "booking_disabled", "Online booking is disabled for this venue."
                )
            if party_size < venue["min_party_size"] or party_size > venue["max_party_size"]:
                raise BookingError(
                    422,
                    "unsupported_party_size",
                    (
                        f"This venue accepts parties from {venue['min_party_size']} "
                        f"to {venue['max_party_size']} in the demo."
                    ),
                )
            slots = conn.execute(text("""
                SELECT slot_id, starts_at, ends_at, seating_type, remaining_capacity
                FROM booking.slots
                WHERE venue_id = :v
                  AND (starts_at AT TIME ZONE CAST(:tz AS text))::date = :d
                  AND starts_at > :now AND status = 'open' AND remaining_capacity >= :n
                ORDER BY starts_at
            """), {"v": venue_id, "tz": venue["timezone"], "d": requested_date, "now": now,
                   "n": party_size}).mappings().all()
            return {
                "venue": self._venue_record(venue),
                "date": requested_date,
                "party_size": party_size,
                "slots": [dict(s) for s in slots],
            }

    @staticmethod
    def _idempotency(conn, scope: str, key: str):
        return conn.execute(text(
            "SELECT fingerprint, resource_id FROM booking.idempotency_records WHERE scope = :s AND key = :k"),
            {"s": scope, "k": key}).first()

    @staticmethod
    def _hold_by(conn, column: str, value: str) -> dict | None:
        row = conn.execute(text(HOLD_SQL + f" WHERE h.{column} = :v"), {"v": value}).mappings().first()
        return dict(row) if row else None

    def create_hold(
        self,
        *,
        slot_id: str,
        user_id: str,
        party_size: int,
        idempotency_key: str,
    ) -> dict:
        self._expire_holds()
        fingerprint = _fingerprint(slot_id, user_id, party_size)
        for attempt in (1, 2):
            try:
                return self._create_hold(slot_id, user_id, party_size, idempotency_key, fingerprint)
            except IntegrityError:
                # Another request with the same key won the race; the retry finds its record.
                if attempt == 2:
                    raise

    def _create_hold(self, slot_id, user_id, party_size, idempotency_key, fingerprint) -> dict:
        now = self._now()
        with self._tx() as conn:
            existing = self._idempotency(conn, "hold", idempotency_key)
            if existing:
                if existing.fingerprint != fingerprint:
                    raise BookingError(
                        409,
                        "idempotency_conflict",
                        "That Idempotency-Key was already used for another hold request.",
                    )
                return self._hold_public(self._hold_by(conn, "hold_id", existing.resource_id))

            slot = conn.execute(text(
                "SELECT venue_id, starts_at, status, remaining_capacity FROM booking.slots "
                "WHERE slot_id = :s FOR UPDATE"), {"s": slot_id}).mappings().first()
            if not slot:
                raise BookingError(404, "slot_not_found", "The booking slot does not exist.")
            venue = self._venue(conn, slot["venue_id"])

            if slot["status"] != "open" or slot["starts_at"] <= now:
                raise BookingError(409, "slot_unavailable", "The slot is not available.")
            if party_size < venue["min_party_size"] or party_size > venue["max_party_size"]:
                raise BookingError(
                    422,
                    "unsupported_party_size",
                    "The party size is outside this venue's supported range.",
                )
            if slot["remaining_capacity"] < party_size:
                raise BookingError(
                    409,
                    "slot_unavailable",
                    "The slot no longer has enough capacity for this party.",
                )

            conn.execute(text(
                "UPDATE booking.slots SET remaining_capacity = remaining_capacity - :n WHERE slot_id = :s"),
                {"n": party_size, "s": slot_id})
            hold_id = f"hold_{uuid4().hex[:12]}"
            conn.execute(text("""
                INSERT INTO booking.holds (hold_id, hold_token, slot_id, user_ref, party_size, expires_at, created_at)
                VALUES (:id, :token, :slot, :user, :n, :expires, :now)
            """), {"id": hold_id, "token": uuid4().hex, "slot": slot_id, "user": user_id, "n": party_size,
                   "expires": now + timedelta(minutes=self.hold_minutes), "now": now})
            conn.execute(text("""
                INSERT INTO booking.idempotency_records (scope, key, fingerprint, resource_id)
                VALUES ('hold', :k, :f, :r)
            """), {"k": idempotency_key, "f": fingerprint, "r": hold_id})
            return self._hold_public(self._hold_by(conn, "hold_id", hold_id))

    @staticmethod
    def _hold_public(record: dict) -> dict:
        return {
            "hold_id": record["hold_id"],
            "hold_token": record["hold_token"],
            "slot_id": record["slot_id"],
            "venue_id": record["venue_id"],
            "user_id": record["user_id"],
            "party_size": int(record["party_size"]),
            "status": record["status"],
            "expires_at": record["expires_at"],
            "created_at": record["created_at"],
        }

    def get_hold(self, hold_id: str) -> dict:
        self._expire_holds()
        with self._tx() as conn:
            hold = self._hold_by(conn, "hold_id", hold_id)
            if not hold:
                raise BookingError(404, "hold_not_found", "The hold does not exist.")
            return self._hold_public(hold)

    def release_hold(self, hold_id: str) -> dict:
        self._expire_holds()
        now = self._now()
        with self._tx() as conn:
            locked = conn.execute(text(
                "SELECT slot_id, party_size, status FROM booking.holds WHERE hold_id = :h FOR UPDATE"),
                {"h": hold_id}).first()
            if not locked:
                raise BookingError(404, "hold_not_found", "The hold does not exist.")
            slot_id, party_size, status = locked
            if status == "held":
                conn.execute(text("SELECT 1 FROM booking.slots WHERE slot_id = :s FOR UPDATE"), {"s": slot_id})
                conn.execute(text(
                    "UPDATE booking.holds SET status = 'released', resolved_at = :now WHERE hold_id = :h"),
                    {"h": hold_id, "now": now})
                self._restore_capacity(conn, slot_id, party_size)
            elif status == "confirmed":
                raise BookingError(
                    409,
                    "hold_already_confirmed",
                    "A confirmed hold must be cancelled through its reservation.",
                )
            return self._hold_public(self._hold_by(conn, "hold_id", hold_id))

    # ── reservations ─────────────────────────────────────────────────────────

    @staticmethod
    def _reservation_by_id(conn, reservation_id: str) -> dict | None:
        row = conn.execute(text(RESERVATION_SQL + " WHERE r.reservation_id = :r"),
                           {"r": reservation_id}).mappings().first()
        return dict(row) if row else None

    def confirm_reservation(
        self,
        *,
        hold_token: str,
        user_id: str,
        guest_name: str,
        guest_email: str,
        guest_phone: str | None,
        special_requests: str | None,
        idempotency_key: str,
        accept_cancellation_policy: bool = False,
    ) -> dict:
        self._expire_holds()
        for attempt in (1, 2):
            try:
                return self._confirm(
                    hold_token, user_id, guest_name, guest_email, guest_phone,
                    special_requests, idempotency_key, accept_cancellation_policy,
                )
            except IntegrityError:
                if attempt == 2:
                    raise

    def _confirm(self, hold_token, user_id, guest_name, guest_email, guest_phone,
                 special_requests, idempotency_key, accept_cancellation_policy) -> dict:
        now = self._now()
        with self._tx() as conn:
            replay = self._replayed_confirmation(conn, hold_token, user_id, idempotency_key)
            if replay:
                return replay

            hold = conn.execute(text("""
                SELECT hold_id, slot_id, user_ref, party_size, status, expires_at
                FROM booking.holds WHERE hold_token = :t FOR UPDATE
            """), {"t": hold_token}).mappings().first()
            if not hold:
                raise BookingError(404, "hold_not_found", "The hold token is invalid.")
            # A retry that queued behind the first request on this lock finds its result now.
            replay = self._replayed_confirmation(conn, hold_token, user_id, idempotency_key)
            if replay:
                return replay
            if hold["user_ref"] != user_id:
                raise BookingError(403, "hold_owner_mismatch", "The hold belongs to another user.")
            if hold["status"] == "expired" or (hold["status"] == "held" and hold["expires_at"] <= now):
                raise BookingError(410, "hold_expired", "The hold has expired.")
            if hold["status"] == "released":
                raise BookingError(409, "hold_released", "The hold was released.")
            if hold["status"] == "confirmed":
                raise BookingError(
                    409,
                    "hold_already_confirmed",
                    "The hold has already been used for a reservation.",
                )

            slot = conn.execute(text("SELECT venue_id, starts_at FROM booking.slots WHERE slot_id = :s"),
                                {"s": hold["slot_id"]}).mappings().one()
            venue = self._venue(conn, slot["venue_id"])
            policy = self._policy(venue)
            if policy and not accept_cancellation_policy:
                raise BookingError(
                    409,
                    "cancellation_policy_not_accepted",
                    (
                        f"This venue charges ${policy['fee_cents'] / 100:.2f} for "
                        f"cancellations within {policy['free_cancellation_hours']} "
                        "hours of the reservation. Set accept_cancellation_policy "
                        "to true to confirm."
                    ),
                )
            free_until = slot["starts_at"] - timedelta(hours=policy["free_cancellation_hours"]) if policy else None

            reservation_id = f"res_{uuid4().hex[:12]}"
            for _ in range(5):  # confirmation codes are short; retry on the rare collision
                created = conn.execute(text("""
                    INSERT INTO booking.reservations
                        (reservation_id, confirmation_code, hold_id, slot_id, user_ref, guest_name, guest_email,
                         guest_phone, party_size, special_requests, cancellation_fee_cents,
                         free_cancellation_hours, free_cancellation_until, created_at, updated_at)
                    VALUES (:id, :code, :hold, :slot, :user, :name, :email, :phone, :n, :requests, :fee,
                            :hours, :until, :now, :now)
                    ON CONFLICT (confirmation_code) DO NOTHING
                """), {"id": reservation_id, "code": f"SA-{uuid4().hex[:6].upper()}", "hold": hold["hold_id"],
                       "slot": hold["slot_id"], "user": user_id, "name": guest_name, "email": guest_email,
                       "phone": guest_phone, "n": hold["party_size"], "requests": special_requests,
                       "fee": venue["cancellation_fee_cents"], "hours": venue["free_cancellation_hours"],
                       "until": free_until, "now": now}).rowcount
                if created:
                    break
            else:
                raise BookingError(503, "try_again", "Could not allocate a confirmation code.")

            conn.execute(text(
                "UPDATE booking.holds SET status = 'confirmed', resolved_at = :now WHERE hold_id = :h"),
                {"h": hold["hold_id"], "now": now})
            conn.execute(text("""
                INSERT INTO booking.reservation_events (reservation_id, type, actor, data, created_at)
                VALUES (:r, 'confirmed', 'guest', CAST(:data AS jsonb), :now)
            """), {"r": reservation_id, "data": "{}", "now": now})
            conn.execute(text("""
                INSERT INTO booking.idempotency_records (scope, key, fingerprint, resource_id)
                VALUES ('reservation', :k, :f, :r)
            """), {"k": idempotency_key, "f": _fingerprint(hold["hold_id"], user_id), "r": reservation_id})
            return self._reservation_public(self._reservation_by_id(conn, reservation_id))

    def _replayed_confirmation(self, conn, hold_token, user_id, idempotency_key) -> dict | None:
        """The original reservation if this key was already used for the same request."""
        existing = self._idempotency(conn, "reservation", idempotency_key)
        if not existing:
            return None
        requested = self._hold_by(conn, "hold_token", hold_token)
        fingerprint = _fingerprint(requested["hold_id"], user_id) if requested else None
        if existing.fingerprint != fingerprint:
            raise BookingError(
                409,
                "idempotency_conflict",
                "That Idempotency-Key was already used for another reservation.",
            )
        return self._reservation_public(self._reservation_by_id(conn, existing.resource_id))

    @staticmethod
    def _reservation_public(record: dict) -> dict:
        return {
            "reservation_id": record["reservation_id"],
            "confirmation_code": record["confirmation_code"],
            "hold_id": record["hold_id"],
            "slot_id": record["slot_id"],
            "venue_id": record["venue_id"],
            "venue_name": record["venue_name"],
            "user_id": record["user_id"],
            "guest": {
                "name": record["guest_name"],
                "email": record["guest_email"],
                "phone": record.get("guest_phone"),
            },
            "party_size": int(record["party_size"]),
            "starts_at": record["starts_at"],
            "ends_at": record["ends_at"],
            "seating_type": record["seating_type"],
            "special_requests": record.get("special_requests"),
            "status": record["status"],
            "created_at": record["created_at"],
            "cancelled_at": record.get("cancelled_at"),
            "cancelled_by": record.get("cancelled_by"),
            "cancellation_policy": BookingStore._policy(record),
            "free_cancellation_until": record.get("free_cancellation_until"),
            "cancellation_fee_charged_cents": int(record.get("cancellation_fee_charged_cents") or 0),
        }

    def get_reservation(self, reservation_id: str) -> dict:
        with self._tx() as conn:
            reservation = self._reservation_by_id(conn, reservation_id)
            if not reservation:
                raise BookingError(404, "reservation_not_found", "The reservation does not exist.")
            return self._reservation_public(reservation)

    def list_reservations(self, user_id: str | None = None, status: str | None = None) -> list[dict]:
        with self._tx() as conn:
            rows = conn.execute(text(
                RESERVATION_SQL + " WHERE (CAST(:u AS text) IS NULL OR r.user_ref = :u) "
                "AND (CAST(:st AS text) IS NULL OR r.status = :st) "
                "ORDER BY r.created_at DESC, r.reservation_id"),
                {"u": user_id or None, "st": status or None}).mappings().all()
            return [self._reservation_public(dict(r)) for r in rows]

    def cancel_reservation(self, reservation_id: str, cancelled_by: str = "guest",
                           reason: str | None = None) -> dict:
        """Cancel once; a repeat returns the reservation unchanged.

        A late guest cancellation records the venue's fee once. A cancellation by the
        venue never charges the guest; its optional `reason` is kept in the event.
        """
        now = self._now()
        with self._tx() as conn:
            row = conn.execute(text("""
                SELECT slot_id, party_size, status, cancellation_fee_cents, free_cancellation_until
                FROM booking.reservations WHERE reservation_id = :r FOR UPDATE
            """), {"r": reservation_id}).mappings().first()
            if not row:
                raise BookingError(404, "reservation_not_found", "The reservation does not exist.")
            if row["status"] == "confirmed":
                fee = row["cancellation_fee_cents"]
                late = fee is not None and now >= row["free_cancellation_until"]
                charged = int(fee) if late and cancelled_by == "guest" else 0
                conn.execute(text("SELECT 1 FROM booking.slots WHERE slot_id = :s FOR UPDATE"),
                             {"s": row["slot_id"]})
                conn.execute(text("""
                    UPDATE booking.reservations
                    SET status = 'cancelled', cancelled_at = :now, cancelled_by = :by, updated_at = :now
                    WHERE reservation_id = :r
                """), {"r": reservation_id, "now": now, "by": cancelled_by})
                self._restore_capacity(conn, row["slot_id"], row["party_size"])
                if charged > 0:
                    conn.execute(text("""
                        INSERT INTO booking.charges (reservation_id, kind, amount_cents, created_at)
                        VALUES (:r, 'late_cancellation_fee', :amount, :now)
                        ON CONFLICT (reservation_id, kind) DO NOTHING
                    """), {"r": reservation_id, "amount": charged, "now": now})
                conn.execute(text("""
                    INSERT INTO booking.reservation_events (reservation_id, type, actor, data, created_at)
                    VALUES (:r, 'cancelled', :by, CAST(:data AS jsonb), :now)
                """), {"r": reservation_id, "by": cancelled_by, "now": now,
                       "data": json.dumps({"fee_cents": charged, **({"reason": reason} if reason else {})})})
            return self._reservation_public(self._reservation_by_id(conn, reservation_id))

    def list_events(self, reservation_id: str, after: int = 0) -> list[dict]:
        """A reservation's history, oldest first. `after` is the last event_id the caller has seen."""
        with self._tx() as conn:
            if not conn.execute(text("SELECT 1 FROM booking.reservations WHERE reservation_id = :r"),
                                {"r": reservation_id}).first():
                raise BookingError(404, "reservation_not_found", "The reservation does not exist.")
            rows = conn.execute(text("""
                SELECT event_id, reservation_id, type, actor, data, created_at
                FROM booking.reservation_events
                WHERE reservation_id = :r AND event_id > :after ORDER BY event_id
            """), {"r": reservation_id, "after": after}).mappings().all()
            return [dict(r) for r in rows]

    def state_summary(self) -> dict:
        self._expire_holds()
        with self._tx() as conn:
            counts = conn.execute(text("""
                SELECT (SELECT count(*) FROM booking.venues),
                       (SELECT count(*) FROM booking.slots),
                       (SELECT count(*) FROM booking.slots WHERE status = 'open')
            """)).one()
            holds = conn.execute(text("SELECT status, count(*) FROM booking.holds GROUP BY status")).all()
            reservations = conn.execute(
                text("SELECT status, count(*) FROM booking.reservations GROUP BY status")).all()
            return {
                "venues": counts[0],
                "slots": counts[1],
                "open_slots": counts[2],
                "holds_by_status": {k: int(v) for k, v in holds},
                "reservations_by_status": {k: int(v) for k, v in reservations},
            }
