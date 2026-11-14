# Booking: a demo reservation provider

[← Back to the README](../../README.md)

A separate service that behaves like a real reservation platform. How SeatAll's agent guards the booking itself is in [The agent](AGENT.md#how-a-guarded-action-works).

## Booking service

`apps/fake_booking` is a standalone FastAPI application on **port 8090** that behaves like a small external reservation platform (it stands in for something like OpenTable). **All availability, holds and confirmations are demos. No reservation is made with a restaurant**, and every venue, hold and reservation response carries `"booking_mode": "demo"`.

What it supports:

- Registration of normalized Google Places results, keyed by `place_id`, with a stable Place ID to provider venue ID mapping. It starts with no venues.
- Fourteen days of simulated slots per registered restaurant, topped up on every registration; repeated registration keeps existing inventory and bookings.
- Availability filtered by venue, date and party size, in venue-local dates and time zones; past slots are excluded.
- Five-minute capacity holds, with lazy expiry that gives capacity back exactly once.
- Capacity updates inside row-locked Postgres transactions, safe across several processes.
- Idempotency keys for hold and confirmation requests, and reservation confirmation codes.
- Reservation lookup, filtering and cancellation, with a simulated $20 late-cancellation fee at expensive venues.
- Development state summary and reset endpoints, and interactive OpenAPI docs.

All state lives in its own schema (`booking`) with its own database role and migrations; SeatAll only talks to it over HTTP with a service key. If a venue cancels (the demo button, `SEATALL_DEMO_TOOLS=true`), SeatAll notices on its side (`booking_sync.py`), puts the plan back to planning, tells the group and offers another table. Data model: [`docs/BOOKING_SERVICE_DATA_MODEL.md`](../BOOKING_SERVICE_DATA_MODEL.md).

