from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from threading import RLock
from uuid import NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

import pandas as pd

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


VENUE_COLUMNS = [
    "venue_id",
    "google_place_id",
    "name",
    "address",
    "timezone",
    "min_party_size",
    "max_party_size",
    "booking_enabled",
    "price_level",
    "cancellation_fee_cents",
    "free_cancellation_hours",
]

SLOT_COLUMNS = [
    "slot_id",
    "venue_id",
    "starts_at",
    "ends_at",
    "seating_type",
    "total_capacity",
    "remaining_capacity",
    "status",
]

HOLD_COLUMNS = [
    "hold_id",
    "hold_token",
    "idempotency_key",
    "slot_id",
    "venue_id",
    "user_id",
    "party_size",
    "status",
    "expires_at",
    "created_at",
]

RESERVATION_COLUMNS = [
    "reservation_id",
    "confirmation_code",
    "idempotency_key",
    "hold_id",
    "slot_id",
    "venue_id",
    "venue_name",
    "user_id",
    "guest_name",
    "guest_email",
    "guest_phone",
    "party_size",
    "starts_at",
    "ends_at",
    "seating_type",
    "special_requests",
    "status",
    "created_at",
    "cancelled_at",
    "cancellation_fee_cents",
    "free_cancellation_hours",
    "free_cancellation_until",
    "cancellation_fee_charged_cents",
]


def normalize_price_level(value: str | int | None) -> str | None:
    """Map a Places priceLevel (enum name or 0-4) to its enum name."""
    if value is None or value == "PRICE_LEVEL_UNSPECIFIED":
        return None
    if isinstance(value, int):
        return PRICE_LEVELS[value] if 0 <= value < len(PRICE_LEVELS) else None
    return value


def cancellation_policy_fields(price_level: str | None) -> dict:
    if price_level in CANCELLATION_POLICY_PRICE_LEVELS:
        return {
            "cancellation_fee_cents": CANCELLATION_FEE_CENTS,
            "free_cancellation_hours": FREE_CANCELLATION_HOURS,
        }
    return {"cancellation_fee_cents": None, "free_cancellation_hours": None}


class BookingStore:
    """Thread-safe, restart-resettable reservation state held in pandas DataFrames."""

    def __init__(
        self,
        hold_minutes: int = 5,
        seed_days: int = 14,
        now_fn: Callable[[], datetime] | None = None,
    ):
        if seed_days < 1:
            raise ValueError("seed_days must be at least 1")
        self.hold_minutes = hold_minutes
        self.seed_days = seed_days
        self._now_fn = now_fn
        self._lock = RLock()
        self.reset()

    def _now(self) -> datetime:
        now = self._now_fn() if self._now_fn else datetime.now(CHICAGO)
        if now.tzinfo is None:
            return now.replace(tzinfo=CHICAGO)
        return now.astimezone(CHICAGO)

    def reset(self) -> None:
        with self._lock:
            self.venues_df = pd.DataFrame(columns=VENUE_COLUMNS)
            self.slots_df = pd.DataFrame(columns=SLOT_COLUMNS)
            self.holds_df = pd.DataFrame(columns=HOLD_COLUMNS)
            self.reservations_df = pd.DataFrame(columns=RESERVATION_COLUMNS)

    def register_google_place(
        self, *, place_id: str, name: str, address: str,
        venue_timezone: str = "America/Chicago",
        price_level: str | int | None = None,
    ) -> dict:
        """Create demo inventory once per Place ID, preserving all booking state.

        A repeat registration only backfills a price level that was unknown;
        a known price level (and so the cancellation policy) never changes.
        """
        price_level = normalize_price_level(price_level)
        with self._lock:
            matches = self.venues_df.index[
                self.venues_df["google_place_id"] == place_id
            ].tolist()
            if matches:
                index = matches[0]
                existing = self._one(self.venues_df.loc[[index]])
                if existing["price_level"] is None and price_level is not None:
                    fields = {
                        "price_level": price_level,
                        **cancellation_policy_fields(price_level),
                    }
                    for column, value in fields.items():
                        self.venues_df.at[index, column] = value
                    existing = self._one(self.venues_df.loc[[index]])
                return self._venue_record(existing)

            venue = {
                "venue_id": f"venue_{uuid5(NAMESPACE_URL, 'google-place:' + place_id).hex}",
                "google_place_id": place_id,
                "name": name,
                "address": address,
                "timezone": venue_timezone,
                "min_party_size": 1,
                "max_party_size": 8,
                "booking_enabled": True,
                "price_level": price_level,
                **cancellation_policy_fields(price_level),
            }
            slots = pd.DataFrame(self._seed_slots(venue), columns=SLOT_COLUMNS)
            venues = pd.DataFrame([venue], columns=VENUE_COLUMNS)
            self.venues_df = (
                venues if self.venues_df.empty
                else pd.concat([self.venues_df, venues], ignore_index=True)
            )
            self.slots_df = (
                slots if self.slots_df.empty
                else pd.concat([self.slots_df, slots], ignore_index=True)
            )
            return self._venue_record(venue)

    def _seed_slots(self, venue: dict) -> list[dict]:
        records = []
        venue_tz = ZoneInfo(venue["timezone"])
        first_day = self._now().astimezone(venue_tz).date()
        service_times = [time(17, 0), time(18, 30), time(20, 0), time(21, 30)]
        seating_types = ["standard", "standard", "counter", "bar"]

        for day_offset in range(self.seed_days):
            service_date = first_day + timedelta(days=day_offset)
            for time_index, service_time in enumerate(service_times):
                starts_at = datetime.combine(
                    service_date, service_time, tzinfo=venue_tz
                ).astimezone(timezone.utc)
                capacity = 12 + (time_index % 3) * 4
                records.append(
                    {
                        "slot_id": (
                            f"slot_{venue['venue_id'].removeprefix('venue_')}_"
                            f"{service_date:%Y%m%d}_{service_time:%H%M}"
                        ),
                        "venue_id": venue["venue_id"],
                        "starts_at": starts_at,
                        "ends_at": starts_at + timedelta(minutes=90),
                        "seating_type": seating_types[time_index],
                        "total_capacity": capacity,
                        "remaining_capacity": capacity,
                        "status": "open",
                    }
                )
        return records

    @staticmethod
    def _records(frame: pd.DataFrame) -> list[dict]:
        records = []
        for record in frame.to_dict(orient="records"):
            records.append(
                {
                    key: (None if pd.isna(value) else value)
                    for key, value in record.items()
                }
            )
        return records

    @staticmethod
    def _one(frame: pd.DataFrame) -> dict | None:
        records = BookingStore._records(frame.head(1))
        return records[0] if records else None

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

    def _venue_locked(self, venue_id: str) -> dict:
        venue = self._one(self.venues_df[self.venues_df["venue_id"] == venue_id])
        if not venue:
            raise BookingError(404, "venue_not_found", "The venue does not exist.")
        return venue

    def _slot_locked(self, slot_id: str) -> tuple[int, dict]:
        matches = self.slots_df.index[self.slots_df["slot_id"] == slot_id].tolist()
        if not matches:
            raise BookingError(404, "slot_not_found", "The booking slot does not exist.")
        index = matches[0]
        return index, self._one(self.slots_df.loc[[index]])

    def _restore_capacity_locked(self, slot_id: str, party_size: int) -> None:
        slot_index, slot = self._slot_locked(slot_id)
        restored = min(
            int(slot["total_capacity"]),
            int(slot["remaining_capacity"]) + int(party_size),
        )
        self.slots_df.at[slot_index, "remaining_capacity"] = restored

    def _expire_holds_locked(self) -> int:
        if self.holds_df.empty:
            return 0

        now = self._now()
        expired_indexes = self.holds_df.index[
            (self.holds_df["status"] == "held")
            & (self.holds_df["expires_at"] <= now)
        ].tolist()

        for index in expired_indexes:
            hold = self.holds_df.loc[index]
            self._restore_capacity_locked(hold["slot_id"], int(hold["party_size"]))
            self.holds_df.at[index, "status"] = "expired"

        return len(expired_indexes)

    def list_venues(self) -> list[dict]:
        with self._lock:
            return [
                self._venue_record(venue)
                for venue in self._records(self.venues_df.sort_values("name"))
            ]

    def get_venue(self, venue_id: str) -> dict:
        with self._lock:
            return self._venue_record(self._venue_locked(venue_id))

    def find_venue_by_google_place_id(self, google_place_id: str) -> dict:
        with self._lock:
            venue = self._one(
                self.venues_df[
                    self.venues_df["google_place_id"] == google_place_id
                ]
            )
            if not venue:
                raise BookingError(
                    404,
                    "venue_not_bookable",
                    "No demo booking venue is mapped to that Google Place ID.",
                )
            return self._venue_record(venue)

    def availability(
        self, venue_id: str, requested_date: date, party_size: int
    ) -> dict:
        with self._lock:
            self._expire_holds_locked()
            venue = self._venue_locked(venue_id)

            if not venue["booking_enabled"]:
                raise BookingError(
                    409, "booking_disabled", "Online booking is disabled for this venue."
                )
            if party_size < int(venue["min_party_size"]) or party_size > int(
                venue["max_party_size"]
            ):
                raise BookingError(
                    422,
                    "unsupported_party_size",
                    (
                        f"This venue accepts parties from {venue['min_party_size']} "
                        f"to {venue['max_party_size']} in the demo."
                    ),
                )

            mask = (
                (self.slots_df["venue_id"] == venue_id)
                & (
                    self.slots_df["starts_at"].dt.tz_convert(venue["timezone"]).dt.date
                    == requested_date
                )
                & (self.slots_df["starts_at"] > self._now())
                & (self.slots_df["status"] == "open")
                & (self.slots_df["remaining_capacity"] >= party_size)
            )
            slots = self.slots_df.loc[
                mask,
                [
                    "slot_id",
                    "starts_at",
                    "ends_at",
                    "seating_type",
                    "remaining_capacity",
                ],
            ].sort_values("starts_at")
            return {
                "venue": self._venue_record(venue),
                "date": requested_date,
                "party_size": party_size,
                "slots": self._records(slots),
            }

    def create_hold(
        self,
        *,
        slot_id: str,
        user_id: str,
        party_size: int,
        idempotency_key: str,
    ) -> dict:
        with self._lock:
            self._expire_holds_locked()

            existing = self._one(
                self.holds_df[
                    self.holds_df["idempotency_key"] == idempotency_key
                ]
            )
            if existing:
                same_request = (
                    existing["slot_id"] == slot_id
                    and existing["user_id"] == user_id
                    and int(existing["party_size"]) == party_size
                )
                if not same_request:
                    raise BookingError(
                        409,
                        "idempotency_conflict",
                        "That Idempotency-Key was already used for another hold request.",
                    )
                return self._hold_record(existing)

            slot_index, slot = self._slot_locked(slot_id)
            venue = self._venue_locked(slot["venue_id"])
            now = self._now()

            if slot["status"] != "open" or slot["starts_at"] <= now:
                raise BookingError(409, "slot_unavailable", "The slot is not available.")
            if party_size < int(venue["min_party_size"]) or party_size > int(
                venue["max_party_size"]
            ):
                raise BookingError(
                    422,
                    "unsupported_party_size",
                    "The party size is outside this venue's supported range.",
                )
            if int(slot["remaining_capacity"]) < party_size:
                raise BookingError(
                    409,
                    "slot_unavailable",
                    "The slot no longer has enough capacity for this party.",
                )

            self.slots_df.at[slot_index, "remaining_capacity"] = (
                int(slot["remaining_capacity"]) - party_size
            )
            record = {
                "hold_id": f"hold_{uuid4().hex[:12]}",
                "hold_token": uuid4().hex,
                "idempotency_key": idempotency_key,
                "slot_id": slot_id,
                "venue_id": slot["venue_id"],
                "user_id": user_id,
                "party_size": party_size,
                "status": "held",
                "expires_at": now + timedelta(minutes=self.hold_minutes),
                "created_at": now,
            }
            self.holds_df = pd.concat(
                [self.holds_df, pd.DataFrame([record])], ignore_index=True
            )
            return self._hold_record(record)

    @staticmethod
    def _hold_record(record: dict) -> dict:
        """Return the public hold shape without internal idempotency metadata."""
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
        with self._lock:
            self._expire_holds_locked()
            hold = self._one(self.holds_df[self.holds_df["hold_id"] == hold_id])
            if not hold:
                raise BookingError(404, "hold_not_found", "The hold does not exist.")
            return self._hold_record(hold)

    def release_hold(self, hold_id: str) -> dict:
        with self._lock:
            self._expire_holds_locked()
            matches = self.holds_df.index[
                self.holds_df["hold_id"] == hold_id
            ].tolist()
            if not matches:
                raise BookingError(404, "hold_not_found", "The hold does not exist.")

            index = matches[0]
            hold = self.holds_df.loc[index]
            if hold["status"] == "held":
                self._restore_capacity_locked(
                    hold["slot_id"], int(hold["party_size"])
                )
                self.holds_df.at[index, "status"] = "released"
            elif hold["status"] == "confirmed":
                raise BookingError(
                    409,
                    "hold_already_confirmed",
                    "A confirmed hold must be cancelled through its reservation.",
                )
            return self._hold_record(self._one(self.holds_df.loc[[index]]))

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
        with self._lock:
            existing = self._one(
                self.reservations_df[
                    self.reservations_df["idempotency_key"] == idempotency_key
                ]
            )
            if existing:
                requested_hold = self._one(
                    self.holds_df[self.holds_df["hold_token"] == hold_token]
                )
                same_request = (
                    requested_hold is not None
                    and existing["hold_id"] == requested_hold["hold_id"]
                    and existing["user_id"] == user_id
                )
                if not same_request:
                    raise BookingError(
                        409,
                        "idempotency_conflict",
                        "That Idempotency-Key was already used for another reservation.",
                    )
                return self._reservation_record(existing)

            self._expire_holds_locked()
            hold_matches = self.holds_df.index[
                self.holds_df["hold_token"] == hold_token
            ].tolist()
            if not hold_matches:
                raise BookingError(404, "hold_not_found", "The hold token is invalid.")

            hold_index = hold_matches[0]
            hold = self.holds_df.loc[hold_index]
            if hold["user_id"] != user_id:
                raise BookingError(
                    403, "hold_owner_mismatch", "The hold belongs to another user."
                )
            if hold["status"] == "expired":
                raise BookingError(410, "hold_expired", "The hold has expired.")
            if hold["status"] == "released":
                raise BookingError(409, "hold_released", "The hold was released.")
            if hold["status"] == "confirmed":
                raise BookingError(
                    409,
                    "hold_already_confirmed",
                    "The hold has already been used for a reservation.",
                )

            _, slot = self._slot_locked(hold["slot_id"])
            venue = self._venue_locked(hold["venue_id"])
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
            free_cancellation_until = (
                slot["starts_at"]
                - timedelta(hours=policy["free_cancellation_hours"])
                if policy else None
            )
            now = self._now()
            record = {
                "reservation_id": f"res_{uuid4().hex[:12]}",
                "confirmation_code": f"SA-{uuid4().hex[:6].upper()}",
                "idempotency_key": idempotency_key,
                "hold_id": hold["hold_id"],
                "slot_id": hold["slot_id"],
                "venue_id": hold["venue_id"],
                "venue_name": venue["name"],
                "user_id": user_id,
                "guest_name": guest_name,
                "guest_email": guest_email,
                "guest_phone": guest_phone,
                "party_size": int(hold["party_size"]),
                "starts_at": slot["starts_at"],
                "ends_at": slot["ends_at"],
                "seating_type": slot["seating_type"],
                "special_requests": special_requests,
                "status": "confirmed",
                "created_at": now,
                "cancelled_at": None,
                "cancellation_fee_cents": venue["cancellation_fee_cents"],
                "free_cancellation_hours": venue["free_cancellation_hours"],
                "free_cancellation_until": free_cancellation_until,
                "cancellation_fee_charged_cents": 0,
            }
            self.reservations_df = pd.concat(
                [self.reservations_df, pd.DataFrame([record])], ignore_index=True
            )
            self.holds_df.at[hold_index, "status"] = "confirmed"
            return self._reservation_record(record)

    @staticmethod
    def _reservation_record(record: dict) -> dict:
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
            "cancellation_policy": BookingStore._policy(record),
            "free_cancellation_until": record.get("free_cancellation_until"),
            "cancellation_fee_charged_cents": int(
                record.get("cancellation_fee_charged_cents") or 0
            ),
        }

    def get_reservation(self, reservation_id: str) -> dict:
        with self._lock:
            reservation = self._one(
                self.reservations_df[
                    self.reservations_df["reservation_id"] == reservation_id
                ]
            )
            if not reservation:
                raise BookingError(
                    404, "reservation_not_found", "The reservation does not exist."
                )
            return self._reservation_record(reservation)

    def list_reservations(
        self, user_id: str | None = None, status: str | None = None
    ) -> list[dict]:
        with self._lock:
            frame = self.reservations_df
            if user_id:
                frame = frame[frame["user_id"] == user_id]
            if status:
                frame = frame[frame["status"] == status]
            if not frame.empty:
                frame = frame.sort_values("created_at", ascending=False)
            return [self._reservation_record(r) for r in self._records(frame)]

    def cancel_reservation(self, reservation_id: str) -> dict:
        with self._lock:
            matches = self.reservations_df.index[
                self.reservations_df["reservation_id"] == reservation_id
            ].tolist()
            if not matches:
                raise BookingError(
                    404, "reservation_not_found", "The reservation does not exist."
                )

            index = matches[0]
            reservation = self._one(self.reservations_df.loc[[index]])
            if reservation["status"] == "confirmed":
                now = self._now()
                deadline = reservation.get("free_cancellation_until")
                fee = reservation.get("cancellation_fee_cents")
                charged = int(fee) if fee is not None and now >= deadline else 0
                self._restore_capacity_locked(
                    reservation["slot_id"], int(reservation["party_size"])
                )
                self.reservations_df.at[index, "status"] = "cancelled"
                self.reservations_df.at[index, "cancelled_at"] = now
                self.reservations_df.at[
                    index, "cancellation_fee_charged_cents"
                ] = charged
            return self._reservation_record(
                self._one(self.reservations_df.loc[[index]])
            )

    def state_summary(self) -> dict:
        with self._lock:
            self._expire_holds_locked()

            def counts(frame: pd.DataFrame) -> dict[str, int]:
                if frame.empty:
                    return {}
                return {
                    str(key): int(value)
                    for key, value in frame["status"].value_counts().items()
                }

            return {
                "venues": len(self.venues_df),
                "slots": len(self.slots_df),
                "open_slots": int((self.slots_df["status"] == "open").sum()),
                "holds_by_status": counts(self.holds_df),
                "reservations_by_status": counts(self.reservations_df),
            }
