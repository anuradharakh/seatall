# SeatAll Demo Booking Provider

Standalone FastAPI application that behaves like a small external restaurant
reservation platform. It registers the same Google Places results returned by
`apps/api`, then generates simulated booking inventory for those restaurants.
It runs as a separate process on **port `8090`**, while the main API uses `8080`.

**All availability, holds, and confirmations are demos. No reservation is made
with a restaurant.** Venue, hold, and reservation responses include
`"booking_mode": "demo"` so callers can label the flow accordingly.

The service starts with **no venues**. The five hardcoded restaurants have been
removed. Register a Google Places result before requesting availability.

All state is stored in Postgres, in its own schema (`booking`) with its own
database role and migrations (`make migrate` from the repo root sets them up;
see `docs/BOOKING_SERVICE_DATA_MODEL.md`). Restarting the process keeps venues,
slots, holds, and reservations. The development reset endpoint removes them all.

## What the demo supports

- Registration of normalized Google Places results, keyed by `place_id`
- Stable Google Place ID to provider venue ID mapping
- Fourteen days of simulated slots per registered restaurant, topped up on every registration
- Repeated registration that preserves existing inventory and bookings
- Availability filtered by venue, date, and party size
- Venue-local dates and timezones; past slots are excluded
- Five-minute capacity holds
- Capacity updates guarded by row locks in Postgres, safe across several processes
- Idempotency keys for hold and confirmation requests
- Reservation confirmation codes
- Reservation lookup, filtering, and cancellation
- Simulated $20 late-cancellation fee at expensive venues
- Lazy hold expiry with capacity restoration
- Development state summary and reset endpoints
- Interactive OpenAPI documentation

Several server processes can share one database: capacity is changed only
inside a transaction that locks the slot, and a hold or reservation gives its
capacity back exactly once.

## How it connects to Google Places

`apps/api/app/services/places_service.py` remains responsible for searching
Google. Forward a selected normalized result to `POST /v1/demo/venues` on this
service. The registration endpoint does not call Google, verify the supplied
metadata, or require another Google API key.

This change provides the booking provider's registration API. The main API and
mobile app do not automatically call it yet. A caller must perform registration
before using the returned `venue_id` for availability and booking.

For example, the following caller-side Python code forwards an existing search
result (`selected_place`) without performing another Google search:

```python
import requests

response = requests.post(
    "http://localhost:8090/v1/demo/venues",
    json=selected_place,
    timeout=10,
)
response.raise_for_status()
venue = response.json()
venue_id = venue["venue_id"]
```

### Registration contract

| Input field | Required | Meaning |
| --- | --- | --- |
| `place_id` | Yes | Actual `place_id` from the normalized Places result |
| `name` | Yes | Restaurant name from that result |
| `address` | Yes | Restaurant address from that result |
| `timezone` | No | IANA timezone; defaults to `America/Chicago` |
| `price_level` | No | Google `priceLevel`, as an enum name such as `PRICE_LEVEL_EXPENSIVE` or as `0`–`4`; sets the cancellation policy |
| `serves_brunch` | No | Google `servesBrunch` (`true`, `false` or `null`); whether the venue gets brunch slots |
| `serves_lunch` | No | Google `servesLunch` (`true`, `false` or `null`); whether the venue gets lunch slots |

You can send the entire normalized place object, including ranking metadata.
Other fields such as `rating`, `maps_url`, `reservable`, and `group_match_score`
are ignored. Required strings must be nonempty. Invalid input returns `422`.
For venues outside Chicago, supply the appropriate `timezone`; the current
Places service does not return one.

Registration returns `200` with a `Venue`, whether newly created or already
registered. `google_place_id` in the response equals the input `place_id`.
Provider IDs are derived from that ID, so restaurants with identical names can
still have different inventory. No `Idempotency-Key` is needed for registration.

Repeated registration of the same Place ID returns the original venue metadata
and timezone. It does not duplicate slots, replenish capacity, or change any
holds or reservations; it only adds the days missing from the window (today up
to `FAKE_BOOKING_SEED_DAYS` ahead), so a venue never runs out of dates. The one exception: if the venue was
first registered without a `price_level`, a later registration that includes
one fills it in, along with the cancellation policy. A known price level never
changes. The service times (below) are picked at first registration and never
change: a later `serves_brunch` or `serves_lunch` is ignored.

### Cancellation policy

Venues registered with `PRICE_LEVEL_EXPENSIVE` (`3`) or
`PRICE_LEVEL_VERY_EXPENSIVE` (`4`) get a **simulated** late-cancellation policy:
$20 per reservation, regardless of party size, when a reservation is cancelled
less than 24 hours before its start time. **No payment is collected**; the fee
is only recorded. Other price levels, and venues with no price level, cancel for
free.

- `Venue` and `AvailabilityResponse.venue` include `cancellation_policy`
  (`fee_cents`, `currency`, `free_cancellation_hours`), or `null` when there is
  none. Show it to the user before confirming.
- At a policy venue, `POST /v1/reservations` must include
  `"accept_cancellation_policy": true`. Otherwise it returns
  `409 cancellation_policy_not_accepted` and the hold stays active so the
  caller can retry with acceptance.
- Each reservation stores a copy of the policy and its `free_cancellation_until`
  time (start time minus 24 hours), so later venue changes never alter it.
- Cancelling sets `cancellation_fee_charged_cents` to `2000` at or after
  `free_cancellation_until`, and to `0` before it. Cancelling again does not
  charge again. Releasing or expiring a hold is always free.

### Simulated inventory

Each newly registered venue has these demo settings:

- Parties of 1 through 8; demo booking enabled regardless of `reservable`
- Dinner slots at 17:00, 18:30, 20:00, and 21:30 (standard, standard, counter, and bar;
  12, 16, 20, and 12 guests) at every venue
- Brunch slots at 10:00 and 11:00 (12 and 16 guests) if `serves_brunch` is `true`
- Lunch slots every 30 minutes from 12:00 through 15:00 (7 seatings, alternating 16 and
  12 guests) if `serves_lunch` is `true`
- When `serves_brunch` or `serves_lunch` is missing or `null`, a fixed share of
  venues gets that meal (35% brunch, 50% lunch, `FALLBACK_SHARE` in `app/store.py`),
  picked from the Place ID so a venue always gets the same answer
- Daytime slots are standard seating, chosen to match the times SeatAll asks for
  ("brunch" 11:00, "lunch" 12:30, and its time picker's 10:00, 12:00, and 13:00)
- 90-minute duration, every day of the week, in the venue's timezone
- 14 calendar days starting today in the venue's timezone (topped up whenever the venue is registered again)

These settings are generated by this service, not supplied by the restaurant.
They are not derived from Google's opening hours. API slot timestamps use UTC;
the availability `date` parameter is interpreted in the venue's timezone.
Only future slots with enough remaining capacity are returned. Dates outside
the generated range return an empty `slots` list. The window moves forward each
time the venue is registered again (the SeatAll backend does that before every
availability check).

## Database setup

From the repo root: `make db-up` then `make migrate`. This creates the role
`booking_app` and schema `booking` in the local Postgres and applies the
migrations. Settings (all optional locally) are in `.env.example`.
`make booking` starts the service; `make test-booking` runs its tests, which use
the `booking` schema of the `seatall_test` database.

## Setup on Windows PowerShell

```powershell
cd apps\fake_booking
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

## Run the service

From `apps/fake_booking`, with its virtual environment activated:

```powershell
python main.py
```

This starts the service at `http://127.0.0.1:8090`. For local development with
automatic reload, use the explicit port as well:

```powershell
uvicorn main:app --reload --host 0.0.0.0 --port 8090
```

Then open:

- API documentation: <http://localhost:8090/docs>
- Health: <http://localhost:8090/health>
- Registered venues (initially empty): <http://localhost:8090/v1/venues>
- State summary: <http://localhost:8090/v1/debug/state>

## Basic booking walkthrough

First copy a selected restaurant's `place_id`, `name`, and `address` from an
existing main API search response. The prompts below use those values to
register it; they do not run another search:

```powershell
$placeBody = @{
  place_id = Read-Host "Paste place_id from the Places result"
  name = Read-Host "Paste the restaurant name"
  address = Read-Host "Paste the restaurant address"
  timezone = "America/Chicago"
} | ConvertTo-Json

$venue = Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8090/v1/demo/venues `
  -ContentType "application/json" `
  -Body $placeBody
```

Use tomorrow in the venue's timezone so the example also works after tonight's
last slot. This PowerShell example uses Windows' Chicago timezone ID:

```powershell
$chicagoNow = [TimeZoneInfo]::ConvertTimeBySystemTimeZoneId(
  [DateTimeOffset]::UtcNow, "Central Standard Time"
)
$bookingDate = $chicagoNow.AddDays(1).ToString("yyyy-MM-dd")
$availability = Invoke-RestMethod (
  "http://localhost:8090/v1/availability?venue_id=" +
  $venue.venue_id + "&date=" + $bookingDate + "&party_size=4"
)
if ($availability.slots.Count -eq 0) {
  throw "No demo slots found for this date and party size."
}
$slot = $availability.slots[0]
```

Create a temporary hold:

```powershell
$holdBody = @{
  slot_id = $slot.slot_id
  user_id = "user_001"
  party_size = 4
} | ConvertTo-Json

$hold = Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8090/v1/holds `
  -Headers @{ "Idempotency-Key" = [guid]::NewGuid().ToString() } `
  -ContentType "application/json" `
  -Body $holdBody
```

Confirm the reservation:

```powershell
$reservationBody = @{
  hold_token = $hold.hold_token
  user_id = "user_001"
  guest = @{
    name = "Alberto Example"
    email = "alberto@example.com"
    phone = "+1-312-555-0101"
  }
  special_requests = "Vegetarian menu, please."
} | ConvertTo-Json -Depth 3

$reservation = Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8090/v1/reservations `
  -Headers @{ "Idempotency-Key" = [guid]::NewGuid().ToString() } `
  -ContentType "application/json" `
  -Body $reservationBody
```

Cancel it and return capacity to the slot:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri ("http://localhost:8090/v1/reservations/" +
        $reservation.reservation_id + "/cancel")
```

## Tests

```powershell
pytest -q
```

The tests need the local Postgres (`make db-up`) but no Google API key or
external requests; they use synthetic Places-shaped fixtures. They cover registration, duplicate and
concurrent registration, capacity preservation, complete hold/confirm/cancel
behavior, idempotency, capacity conflicts, Google Place mapping, hold expiry,
timezones, past-slot filtering, validation, reset behavior, and the
cancellation policy (price-level mapping, acceptance, fee window, backfill),
the schema and its permissions, and concurrency (no overselling, replayed keys,
double expiry, double cancel).

## Environment options

| Variable | Default | Purpose |
| --- | ---: | --- |
| `FAKE_BOOKING_HOLD_MINUTES` | `5` | Minutes before an unconfirmed hold expires |
| `FAKE_BOOKING_SEED_DAYS` | `14` | Positive number of calendar days kept stocked ahead of today |
| `BOOKING_API_KEY` | empty | Credential callers send as `X-Service-Key`. Required unless `BOOKING_ENV=local`; health probes are exempt |
| `BOOKING_ENV` | `local` | `local`, `demo` or `prod`. In `prod` the debug state/reset endpoints answer 404 |
| `BOOKING_DEMO_TOOLS` | on when local | Enables the venue-cancel demo endpoint |
| `BOOKING_CORS_ORIGINS` | none | Comma-separated browser origins allowed to call the service |
| `BOOKING_DATABASE_URL` | local Docker Postgres | Connection as role `booking_app` (required outside `BOOKING_ENV=local`) |

Set these environment variables before starting the process. Keep at least two
days for the walkthrough that books tomorrow. `python main.py` always uses port
`8090`; when invoking Uvicorn directly, pass `--port 8090`.

## API outline

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Health check |
| `POST` | `/v1/demo/venues` | Register a Google Places result or return its existing venue |
| `GET` | `/v1/venues` | List bookable venues |
| `GET` | `/v1/venues/{venue_id}` | Get one venue |
| `GET` | `/v1/venues/by-google-place/{id}` | Resolve the provider crosswalk |
| `GET` | `/v1/availability` | Search available times |
| `POST` | `/v1/holds` | Hold slot capacity |
| `GET` | `/v1/holds/{hold_id}` | Inspect a hold |
| `DELETE` | `/v1/holds/{hold_id}` | Release a hold |
| `POST` | `/v1/reservations` | Confirm a hold |
| `GET` | `/v1/reservations` | List/filter reservations |
| `GET` | `/v1/reservations/{id}` | Get a reservation |
| `POST` | `/v1/reservations/{id}/cancel` | Cancel, restore capacity, and record any late-cancellation fee |
| `GET` | `/v1/reservations/{id}/events` | History of a reservation (`?after=<event_id>` for new events only) |
| `POST` | `/v1/demo/reservations/{id}/venue-cancel` | Demo only: the venue cancels (never charges the guest). Needs `BOOKING_DEMO_TOOLS` |
| `POST` | `/v1/internal/expire-holds` | Expire overdue holds now (for a scheduler) |
| `GET` | `/health/ready` | Readiness: the database answers |
| `GET` | `/v1/debug/state` | Summarize stored state |
| `POST` | `/v1/debug/reset` | Clear all registered venues and demo booking state |
