# SeatAll — Booking Service Data Model

**Status:** Proposal for review (2026-10-10). Nothing here is built yet; no code or schema has changed.
**Scope:** the data of the demo booking service (`apps/fake_booking`) once it moves from in-memory pandas tables to Postgres, and what the SeatAll backend keeps about a booking once it is confirmed.
**Related:** [`DATA_MODEL.md`](./DATA_MODEL.md) (SeatAll's own schema, source of truth for it) · [`ARCHITECTURE.md`](./ARCHITECTURE.md) decision 11 · [`ROLLOUT_PLAN.md`](./ROLLOUT_PLAN.md) section "Booking service".

---

## 1. Why, and what does not change

Today every venue, slot, hold and reservation lives in Python memory, so a restart erases all reservations while SeatAll still remembers them, and the service cannot run as more than one instance. Moving the state to Postgres fixes both.

**The HTTP API does not change** (same endpoints, same response fields, same error codes), so the SeatAll backend needs no change to keep working. The behavior stays too: 14 days of slots (dinner at 17:00, 18:30, 20:00 and 21:30 everywhere; brunch at 10:00 and 11:00 and lunch every 30 minutes from 12:00 to 15:00 where the place serves them), 90-minute sittings, 5-minute holds, idempotency keys, a simulated $20 late-cancellation fee at expensive venues, and the `"booking_mode": "demo"` label. **No reservation is made with a real restaurant and no money is ever collected.**

## 2. Boundaries: who owns what

```text
 SeatAll backend                                 Booking service
 ───────────────                                 ───────────────
 schema public                                   schema booking
   plans, plan_options, bookings, ...              venues, slots, holds, reservations, ...
   role seatall_app                                role booking_app
         │                                                ▲
         └──────────── HTTP only (never SQL) ─────────────┘
              one Cloud SQL instance, one database
```

| Rule | Why |
|---|---|
| The booking service owns schema `booking`; its database role (`booking_app`) can touch nothing else. SeatAll's role (`seatall_app`) has no privileges on `booking` | A shared database server must not become shared tables. Neither side can read or join the other's data, even by mistake |
| SeatAll refers to the provider's data only by **ids and a snapshot of what it showed the user** (see section 9) | It never copies inventory, capacity or other people's reservations |
| Each service has its **own migrations**; the booking service's version table lives inside its schema | They can change independently; `make migrate` runs both |
| The provider sees only what a real provider would: a guest name, email and phone for the reservation, and an opaque `user_ref` | SeatAll's user table is never shared |

## 3. Conventions

| Topic | Rule |
|---|---|
| Ids | Keep today's public ids as `text` primary keys: `venue_<hex>` (deterministic from the Google place id), `slot_<venue>_<yyyymmdd>_<hhmm>` (deterministic), `hold_<hex>`, `res_<hex>`; confirmation code `SA-XXXXXX` |
| Time | `timestamptz`, stored in UTC; a venue's own clock comes from `venues.timezone` |
| Money | Integer cents plus `currency char(3)` (default `USD`); no floats |
| Enums | Text columns with `CHECK` constraints (same style as SeatAll's schema) |
| History | No deletes of business records: a hold or reservation changes `status`; what happened is in `reservation_events` |
| Audit columns | `created_at` on every table; `updated_at` where rows change |
| Capacity | Changed only inside a transaction holding a row lock on the slot (section 6) |

## 4. Entity overview

```mermaid
erDiagram
    venues ||--o{ slot_templates : "has daily service times"
    venues ||--o{ slots : "offers"
    slots  ||--o{ holds : "is held by"
    holds  ||--o| reservations : "becomes at most one"
    slots  ||--o{ reservations : "seats"
    reservations ||--o{ charges : "may incur"
    reservations ||--o{ reservation_events : "logs"
    idempotency_records }o..o{ holds : "replays return"
    idempotency_records }o..o{ reservations : "replays return"
```

## 5. Tables (schema `booking`)

### `venues`

A bookable place, created on first registration of a Google Places result (repeat registration returns the same row).

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `venue_id` | text | Yes | | PK | `venue_` + uuid5 of the place id (stable across restarts and instances) |
| `google_place_id` | text | Yes | | UNIQUE | The key SeatAll registers with |
| `name` | text | Yes | | | |
| `address` | text | Yes | | | |
| `timezone` | text | Yes | `'America/Chicago'` | IANA name | Defines venue-local days and times |
| `price_level` | text | No | | IN (`PRICE_LEVEL_FREE`, `…_INEXPENSIVE`, `…_MODERATE`, `…_EXPENSIVE`, `…_VERY_EXPENSIVE`) | Google's price level; a known level is never changed, an unknown one may be filled in later |
| `min_party_size` | smallint | Yes | `1` | ≥ 1 | |
| `max_party_size` | smallint | Yes | `8` | ≥ `min_party_size` | |
| `booking_enabled` | boolean | Yes | `true` | | Demo bookings are on regardless of Google's `reservable` flag |
| `slot_minutes` | smallint | Yes | `90` | > 0 | Length of one sitting |
| `cancellation_fee_cents` | integer | No | | ≥ 0 | Set for `EXPENSIVE` and `VERY_EXPENSIVE` (2000); otherwise NULL (free cancellation) |
| `free_cancellation_hours` | integer | No | | ≥ 0 | 24 when there is a fee |
| `currency` | char(3) | Yes | `'USD'` | | |
| `created_at`, `updated_at` | timestamptz | Yes | `now()` | | |

`CHECK`: `cancellation_fee_cents` and `free_cancellation_hours` are both NULL or both set.

### `slot_templates`

The venue's repeating service times. Registration inserts the four demo rows; slots are generated from them, and every registration call tops the window up (below).

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `venue_id` | text | Yes | | PK part, FK → `venues` (cascade) | |
| `local_start` | time | Yes | | PK part | Venue-local start: 17:00, 18:30, 20:00, 21:30, plus 10:00, 11:00 (brunch) and 12:00–15:00 every 30 minutes (lunch) where served; picked at first registration |
| `seating_type` | text | Yes | | IN (`standard`, `counter`, `bar`) | standard, standard, counter, bar |
| `capacity` | smallint | Yes | | > 0 | Guests: 12, 16, 20, 12 |

### `slots`

One bookable sitting on one date. Generated rows, never edited by hand.

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `slot_id` | text | Yes | | PK | `slot_<venue>_<yyyymmdd>_<hhmm>` (venue-local date and time) |
| `venue_id` | text | Yes | | FK → `venues` | |
| `starts_at`, `ends_at` | timestamptz | Yes | | `ends_at > starts_at` | UTC |
| `seating_type` | text | Yes | | same enum | |
| `total_capacity` | smallint | Yes | | > 0 | |
| `remaining_capacity` | smallint | Yes | | 0 ≤ value ≤ `total_capacity` | Guests still bookable (see invariants, section 6) |
| `status` | text | Yes | `'open'` | IN (`open`, `closed`) | `closed` hides a slot (not used by the demo yet) |

`UNIQUE (venue_id, starts_at)`. Index `(venue_id, starts_at)` serves the availability query (venue + date + party size, future slots only).

### `holds`

A temporary claim on capacity (5 minutes by default, `FAKE_BOOKING_HOLD_MINUTES`).

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `hold_id` | text | Yes | | PK | `hold_` + hex |
| `hold_token` | text | Yes | | UNIQUE | Secret the caller presents to confirm; returned when the hold is created |
| `slot_id` | text | Yes | | FK → `slots` | The venue is reached through the slot, so it cannot disagree |
| `user_ref` | text | Yes | | | The caller's opaque id for the person (API field `user_id`). No foreign key |
| `party_size` | smallint | Yes | | > 0 | |
| `status` | text | Yes | `'held'` | IN (`held`, `confirmed`, `expired`, `released`) | |
| `expires_at` | timestamptz | Yes | | | `created_at` + hold minutes |
| `created_at` | timestamptz | Yes | `now()` | | |
| `resolved_at` | timestamptz | No | | | When it left `held` |

Partial index `(expires_at) WHERE status = 'held'` for the expiry sweep.

### `reservations`

A confirmed booking. Created from a hold; at most one per hold.

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `reservation_id` | text | Yes | | PK | `res_` + hex |
| `confirmation_code` | text | Yes | | UNIQUE | `SA-XXXXXX` (shown to the user) |
| `hold_id` | text | Yes | | UNIQUE, FK → `holds` | A hold becomes one reservation at most |
| `slot_id` | text | Yes | | FK → `slots` | Times, seating and venue come from the slot |
| `user_ref` | text | Yes | | | Same value as the hold's; must match to confirm |
| `guest_name` | text | Yes | | | |
| `guest_email` | text | Yes | | | Personal data: see retention, section 8 |
| `guest_phone` | text | No | | | Personal data |
| `party_size` | smallint | Yes | | > 0 | Copied from the hold |
| `special_requests` | text | No | | ≤ 500 characters | |
| `status` | text | Yes | `'confirmed'` | IN (`confirmed`, `cancelled`) | |
| `cancellation_fee_cents` | integer | No | | ≥ 0 | **Snapshot** of the venue's policy at confirmation: later changes never alter it |
| `free_cancellation_hours` | integer | No | | ≥ 0 | Snapshot |
| `free_cancellation_until` | timestamptz | No | | | Slot start minus the free hours; NULL if there is no policy |
| `cancelled_at` | timestamptz | No | | | |
| `cancelled_by` | text | No | | IN (`guest`, `venue`) | Who cancelled; NULL until cancelled |
| `created_at`, `updated_at` | timestamptz | Yes | `now()` | | |

`CHECK`: `status = 'cancelled'` ⇔ `cancelled_at` and `cancelled_by` are set. Index `(user_ref, status)` for the list endpoint.

### `charges`

The simulated money ledger. A row says "this fee would have been charged"; **nothing is ever collected**.

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `charge_id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `reservation_id` | text | Yes | | FK → `reservations` | |
| `kind` | text | Yes | | IN (`late_cancellation_fee`, `deposit`) | The demo only produces the first; `deposit` is reserved for later |
| `amount_cents` | integer | Yes | | > 0 | |
| `currency` | char(3) | Yes | `'USD'` | | |
| `status` | text | Yes | `'recorded'` | IN (`recorded`, `waived`) | |
| `created_at` | timestamptz | Yes | `now()` | | |

`UNIQUE (reservation_id, kind)`: cancelling twice can never record the fee twice. The API's `cancellation_fee_charged_cents` is the sum of this reservation's `recorded` charges (0 when none), so the number lives in one place.

### `idempotency_records`

Makes retries safe. Replaces the key columns that were on holds and reservations.

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `scope` | text | Yes | | PK part, IN (`hold`, `reservation`) | |
| `key` | text | Yes | | PK part | The caller's `Idempotency-Key` |
| `fingerprint` | text | Yes | | | Hash of the request that created it (slot, user, party size; or hold token and user) |
| `resource_id` | text | Yes | | | The hold or reservation it produced |
| `created_at` | timestamptz | Yes | `now()` | | |

Same key and same fingerprint returns the original resource with no new rows; same key with a different fingerprint returns `409 idempotency_conflict` (today's behavior).

### `reservation_events`

Append-only history of each reservation. It is the audit trail and the feed SeatAll will use to notice changes made on the venue's side.

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `event_id` | bigint | Yes | identity | PK | Orders events; usable as a "since" cursor |
| `reservation_id` | text | Yes | | FK → `reservations` | |
| `type` | text | Yes | | IN (`confirmed`, `cancelled`) | Room to grow (`modified`, `no_show`) |
| `actor` | text | Yes | | IN (`guest`, `venue`, `system`) | |
| `data` | jsonb | No | | | e.g. `{"fee_cents": 2000, "reason": "kitchen closed"}` |
| `created_at` | timestamptz | Yes | `now()` | | |

Index `(reservation_id, event_id)`.

## 6. States, invariants and concurrency

```text
hold:         held ──► confirmed          (a reservation was created from it)
                 ├──► expired             (5 minutes passed; capacity returned)
                 └──► released            (the caller let it go; capacity returned)

reservation:  confirmed ──► cancelled     (by guest, or by venue)
```

| # | Invariant | Enforced by |
|---|---|---|
| I1 | `0 ≤ remaining_capacity ≤ total_capacity` | `CHECK` on `slots` |
| I2 | `remaining_capacity = total_capacity − (party of live holds + party of confirmed reservations)` | All capacity changes happen in one transaction that first locks the slot row (`SELECT … FOR UPDATE`). A consistency query in the tests proves it after concurrent runs |
| I3 | A hold yields at most one reservation | `UNIQUE (hold_id)` on `reservations` |
| I4 | Capacity returns **exactly once** per hold or reservation | A status change such as `UPDATE holds SET status='expired' WHERE hold_id=… AND status='held' RETURNING …` restores capacity only if a row came back |
| I5 | A replayed request creates no rows | `idempotency_records` primary key |
| I6 | A cancellation fee is recorded at most once | `UNIQUE (reservation_id, kind)` on `charges` |
| I7 | A reservation can only be confirmed by the person who holds the hold | `user_ref` must match; otherwise `403 hold_owner_mismatch` |

Holds expire **lazily** (every hold, availability or confirm call first expires overdue holds, as today) and can also be swept by a scheduled call using `FOR UPDATE SKIP LOCKED`, so several instances never fight over the same rows. A slot is locked alone per operation, so there is no deadlock risk between operations.

## 7. How the API maps to the tables

| Endpoint | Reads | Writes |
|---|---|---|
| `POST /v1/demo/venues` | `venues`, `slot_templates` | `venues`, `slot_templates` (first time), `slots` (adds any missing days up to 14 ahead; changes nothing already there) |
| `GET /v1/venues`, `/v1/venues/{id}`, `/v1/venues/by-google-place/{id}` | `venues` | |
| `GET /v1/availability` | `venues`, `slots` | `holds` (expiry) |
| `POST /v1/holds` | `slots`, `venues`, `idempotency_records` | `holds`, `slots`, `idempotency_records` |
| `GET /v1/holds/{id}`, `DELETE /v1/holds/{id}` | `holds` | `holds`, `slots` (release) |
| `POST /v1/reservations` | `holds`, `slots`, `venues`, `idempotency_records` | `reservations`, `holds`, `reservation_events`, `idempotency_records` |
| `GET /v1/reservations`, `/v1/reservations/{id}` | `reservations`, `slots`, `venues`, `charges` | |
| `POST /v1/reservations/{id}/cancel` | `reservations`, `slots` | `reservations`, `slots`, `charges`, `reservation_events` |
| `GET /v1/debug/state`, `POST /v1/debug/reset` | counts | wipes tables. **Only when `BOOKING_ENV` is not `prod`** |

New, small and optional (decided in section 10): `GET /v1/reservations/{id}/events` for SeatAll's reconciliation, and a demo-only `POST /v1/demo/reservations/{id}/venue-cancel` that simulates the venue cancelling.

## 8. Operations

| Topic | Decision |
|---|---|
| Schema and role | `CREATE SCHEMA booking AUTHORIZATION booking_app;` The role's `search_path` is `booking`. SeatAll's role is granted nothing on it |
| Migrations | Alembic inside `apps/fake_booking`, with `version_table_schema='booking'`, run by `make migrate` after SeatAll's own |
| Configuration | `BOOKING_DATABASE_URL` (same server, role `booking_app`), `BOOKING_ENV`, existing `FAKE_BOOKING_HOLD_MINUTES` and `FAKE_BOOKING_SEED_DAYS`; small connection pool (3) to stay within a small instance's limit |
| Tests | Alberto's 35 tests are ported to run against the `booking` schema of `seatall_test`, plus new tests for the invariants above (concurrent holds, double expiry, replayed keys, double cancel) |
| Personal data | The provider stores a guest's email and phone only because a real one would. Retention: null both 30 days after the reservation date (a scheduled job, later) |
| Secrets | Hold tokens are plain unique strings with a 5-minute life; see decision D3 |

## 9. The SeatAll side: what is stored when a booking is confirmed

SeatAll keeps its **own** record in `public.bookings` (schema in `DATA_MODEL.md`). It is a reference plus a snapshot of what the person was shown, **not** a copy of the provider's tables.

### What a confirmed booking looks like on both sides

| Fact | Booking service (`booking.*`) | SeatAll (`public.bookings`) |
|---|---|---|
| Which reservation | `reservations.reservation_id` | `external_ref` |
| Confirmation number | `reservations.confirmation_code` | `confirmation_number` |
| Venue and slot | `venues.venue_id`, `slots.slot_id` | `provider_venue_id` (+ `provider_slot_id`, new); the venue *name* lives in the plan option |
| When | `slots.starts_at` / `ends_at` | `start_at` (+ `end_at`, new) |
| Party size | `reservations.party_size` | `party_size` |
| Who | `user_ref`, guest name/email/phone | `booked_by` (SeatAll user), `booking_phone_e164` |
| Cancellation terms shown | policy snapshot on the reservation | `cancellation_policy` (jsonb, same shape) |
| Fee actually charged | `charges` | `cancellation_fee_cents` (new) |
| Status | `reservations.status`, `cancelled_by` | `status`, `cancelled_reason` |
| Which plan and which venue option it is for | (unknown to the provider) | `plan_id`, `option_id` |
| Retry safety | `idempotency_records` | `idempotency_key` |

### Changes proposed to `public.bookings`

| Column | Change | Why |
|---|---|---|
| `end_at` | **Add** (timestamptz) | The sitting's end, from the reservation |
| `confirmed_at` | **Add** (timestamptz) | When it was confirmed; today only `created_at` exists |
| `cancelled_at` | **Add** (timestamptz) | Exists on `plans` but not on the booking itself |
| `cancellation_fee_cents` | **Add** (integer, ≥ 0, null until cancelled) | The fee actually recorded at cancellation, shown to the group and used in evaluations |
| `currency` | **Add** (char(3), default `USD`) | Goes with every money field |
| `deposit_cents` | **Replace** `deposit_required` (boolean) | A boolean cannot say how much; null/0 in the demo |
| `provider_slot_id` | **Add** (text) | Audit trail back to the exact sitting |
| `provider_status` | **Add** (text) | What the provider last said (`confirmed` / `cancelled`); the reconciliation signal |
| `last_synced_at` | **Add** (timestamptz) | When SeatAll last asked the provider |
| `special_requests` | **Add** (text, ≤ 500) | What the person asked for, shown back to them |
| `cancelled_reason` | **Keep** (`by_user`, `by_venue`) | Maps from the provider's `cancelled_by` (`guest` → `by_user`, `venue` → `by_venue`) |
| `status` | **Keep** (`held`, `confirmed`, `failed`, `not_reservable`, `cancelled`) | Hold and confirm happen in one call, so `held` rows are not normally stored |
| Everything else | **Keep** | `plan_id`, `option_id`, `booked_by`, `provider`, `start_at`, `party_size`, `hold_expires_at`, `booking_phone_e164`, `confirmation_number`, `cancellation_policy`, `deep_link`, `provider_venue_id`, `provider_hold_id`, `external_ref`, `idempotency_key` |

**Price.** A restaurant reservation has no price: nothing is charged at booking. The only money values are the cancellation fee (and, in future, a deposit). What the person sees as "price" is the venue's price tier (`$` to `$$$$`), which already lives on the plan option. If tickets or paid events arrive (S17), they get their own price fields on `event_registrations`, not on `bookings`.

**Not stored on the SeatAll side:** slot inventory or capacity, anyone else's reservations, the guest email (it is already on the user record), the provider's hold token.

### Keeping the two in step (reconciliation)

The provider can change a reservation without SeatAll asking (the venue cancels). Rules:
1. When a plan with a confirmed booking is viewed, or the agent works on it, and `last_synced_at` is older than 5 minutes, SeatAll reads the reservation from the provider.
2. If the provider says `cancelled` by the venue: `bookings.status = 'cancelled'`, `cancelled_reason = 'by_venue'`, `cancelled_at` set; the plan returns to `planning` with its options kept, the group is notified, and the agent offers to replan.
3. Later (optional): the provider pushes the event instead of SeatAll polling.

## 10. Decisions for you to confirm

| # | Question | My recommendation |
|---|---|---|
| D1 | Reservations have **no price**, only fee and deposit (section 9) | Yes |
| D2 | Slots: a fixed 14 days from first registration goes stale once data persists (a venue registered today has no tables in three weeks, which would break a demo) | **Registration tops the window up** to 14 days ahead, adding only missing days. SeatAll registers the venue before every check, so this keeps it fresh with no new endpoint or job. Also reset before the demo (decided 2026-10-10: demo for judges, four testers) |
| D3 | `hold_token`: plain unique string, or store only its hash | **Plain** for now: it lives 5 minutes and the service is private. Hash it if the service is ever public |
| D4 | Include `reservation_events` now, and the venue-cancel demo endpoint | **Table now; endpoint in the integration step.** It enables a strong agent demo: the venue cancels, SeatAll notices, the agent replans |
| D5 | Keep today's prefixed text ids as primary keys | Yes: they are already in the API and in SeatAll's rows |
| D6 | Personal-data retention job (null guest email/phone after 30 days) | Later (S19), not now |
| D7 | Record failed or refused booking attempts for evaluating the agent | Later; SeatAll's logs and LangSmith traces cover it for now |

## 11. Out of scope

Real payments, deposits actually collected, real restaurant integrations, multi-currency conversion, per-venue custom schedules and holidays, waitlists, no-show handling, and any user-facing screens (the booking service has none).
