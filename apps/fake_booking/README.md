# SeatAll Demo Booking Provider

Standalone FastAPI application that behaves like a small external restaurant
reservation platform. It is intentionally isolated from `apps/api` and
`apps/mobile` and runs on port `8090`.

All state is held in in-memory pandas DataFrames. Restarting the process, or
calling the development reset endpoint, restores the original demo inventory.

## What the preliminary demo supports

- Five seeded Chicago-style venues and fourteen days of booking slots
- Google Place ID to provider venue ID crosswalk
- Availability filtered by venue, date, and party size
- Five-minute capacity holds
- Atomic in-process capacity updates guarded by a lock
- Idempotency keys for hold and confirmation requests
- Reservation confirmation codes
- Reservation lookup, filtering, and cancellation
- Lazy hold expiry with capacity restoration
- Development state summary and reset endpoints
- Interactive OpenAPI documentation

This is deliberately a single-process demo. pandas DataFrames do not provide
durability or coordination between multiple server workers.

## Setup on Windows PowerShell

```powershell
cd apps\fake_booking
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

## Run the service

```powershell
uvicorn main:app --reload --host 0.0.0.0 --port 8090
```

Then open:

- API documentation: <http://localhost:8090/docs>
- Health: <http://localhost:8090/health>
- Seeded venues: <http://localhost:8090/v1/venues>
- DataFrame state summary: <http://localhost:8090/v1/debug/state>

## Basic booking walkthrough

The seeded slot dates are relative to the day the process starts. First list the
venues and request availability using today's date:

```powershell
$venues = Invoke-RestMethod http://localhost:8090/v1/venues
$venue = $venues[0]
$today = Get-Date -Format yyyy-MM-dd
$availability = Invoke-RestMethod (
  "http://localhost:8090/v1/availability?venue_id=" +
  $venue.venue_id + "&date=" + $today + "&party_size=4"
)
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

The tests cover seeded inventory, complete hold/confirm/cancel behavior,
idempotent holds, capacity conflicts, Google Place mapping, and hold expiry.

## Environment options

| Variable | Default | Purpose |
| --- | ---: | --- |
| `FAKE_BOOKING_HOLD_MINUTES` | `5` | Minutes before an unconfirmed hold expires |
| `FAKE_BOOKING_SEED_DAYS` | `14` | Number of calendar days to seed |

## API outline

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Health check |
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
| `POST` | `/v1/reservations/{id}/cancel` | Cancel and restore capacity |
| `GET` | `/v1/debug/state` | Summarize DataFrame state |
| `POST` | `/v1/debug/reset` | Reset all demo state |

