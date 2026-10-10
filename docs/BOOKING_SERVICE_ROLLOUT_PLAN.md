# SeatAll — Booking Service Rollout Plan

**Goal:** turn the demo booking provider (`apps/fake_booking`) from an in-memory prototype into a small durable service on the shared Postgres, wired into SeatAll, and ready for a live demo to judges.
**Design:** [`BOOKING_SERVICE_DATA_MODEL.md`](./BOOKING_SERVICE_DATA_MODEL.md) (approved 2026-10-10). **Main plan:** [`ROLLOUT_PLAN.md`](./ROLLOUT_PLAN.md).
**People:** Anu (design and database owner), Alberto (service owner, reviews the changes to his code), Beste and Minhae (testing), Claude (implementation).

---

## 1. Decisions that shape this plan

| # | Decision (2026-10-10) |
|---|---|
| Services | Three deployables: **web app**, **backend** (API and agent), **booking service**. One Cloud SQL Postgres instance and database |
| Data | The booking service owns schema `booking` with its own database role and migrations; SeatAll owns `public`. They talk only over HTTP and never read each other's tables |
| Scope | A demo for judges by four testers. We showcase **agent behavior** (tool use, guardrails, replanning, memory); we do not build production-grade infrastructure |
| D1 | A reservation has no price: only the cancellation fee (and, later, a deposit) |
| D2 | Registration **tops the slot window up** to 14 days ahead (no stale demos) |
| D3 | Hold tokens stored plain (5-minute life, private service) |
| D4 | `reservation_events` table now; the demo **venue-cancel** endpoint in step BK5, because it enables the agent's "replan" demo |
| D5 | Keep today's prefixed text ids |
| D6, D7 | Personal-data cleanup job and refused-attempt logging: **later** |
| API | The HTTP contract does not change, so the backend keeps working while the service is rebuilt |

## 2. Working agreement (same as the main plan)

One step at a time. For each step: plan, build, run the tests, show the diff, then **wait for "approved, commit"** before committing. Conventional Commits with a scope (`feat(booking): …`) and a body ending `Plan step: BK<n>`. **Never push, and never change GCP (Cloud SQL, Cloud Run, secrets, IAM), without separate approval.** Update the docs in the same commit as any decision or schema change. Alberto reviews the diff of any step that changes his code before we call it done.

## 3. Steps at a glance

```text
BK1 schema ──► BK2 SQL store ──► BK3 wiring ──┬─► BK4 hardening ──┐
                                              └─► BK5 SeatAll integration ──► BK6 acceptance ──► BK7 deploy ──► BK8 demo readiness
```

| Step | What | Size | Needs GCP? |
|---|---|---|---|
| **BK1** | Schema, role and migrations | S | No |
| **BK2** | SQL store replaces the pandas store; tests ported | **L** | No |
| **BK3** | Service wiring, configuration, `make` targets | S | No |
| **BK4** | Hardening: credential between services, debug tools off in production, expiry across instances | M | No |
| **BK5** | SeatAll integration: new `bookings` columns, reconciliation, venue-cancel and replan | M | No |
| **BK6** | Acceptance: end-to-end scenarios and the QA log | M | No |
| **BK7** | Deploy on Cloud Run and Cloud SQL | M | **Yes, your approval** |
| **BK8** | Demo readiness: reset script, rehearsal, runbook | S | Partly |

## 4. The steps in detail

### BK1 — Schema, role and migrations

- [x] Alembic inside `apps/fake_booking` with its version table in schema `booking`
- [x] Migration `0001` creates the eight tables from the data model (`venues`, `slot_templates`, `slots`, `holds`, `reservations`, `charges`, `idempotency_records`, `reservation_events`) with every constraint and index
- [x] A local setup script creates role `booking_app` and schema `booking` (and grants nothing on `public`); `make migrate` runs it, then both services' migrations
- [x] Tests on `seatall_test`: upgrade and downgrade are clean; each `CHECK`, unique and foreign key rejects bad data; **`seatall_app` cannot read `booking` and `booking_app` cannot read `public`**

**Done when:** `make migrate` builds both schemas; the permission test proves the boundary.

### BK2 — SQL store (the big one)

- [x] A repository with the same method names and results as today's `BookingStore`, using SQLAlchemy and the `booking_app` role
- [x] Capacity changes only inside a transaction that locks the slot row; status changes guarded so capacity returns **exactly once**
- [x] Idempotency through `idempotency_records` (same key and request returns the original; same key and different request is `409`)
- [x] Hold expiry: lazy on every call, plus a sweep that uses `FOR UPDATE SKIP LOCKED`
- [x] Registration generates slots from `slot_templates` and **tops the window up** on every call (D2)
- [x] Cancellation records the fee once in `charges` and an event in `reservation_events`
- [x] Alberto's 35 tests ported to run against Postgres **without changing what they assert**; pandas removed from the requirements
- [x] New invariant tests: concurrent holds on one slot never oversell; double expiry and double cancel change nothing; replayed keys create no rows; remaining capacity always matches holds plus reservations

**Done when:** all ported and new tests pass, and the HTTP responses have the same fields and values as before (timestamps are now always in UTC).

### BK3 — Wiring and configuration

- [x] `BOOKING_DATABASE_URL`, `BOOKING_ENV`, small pool size; `/health` and a `/health/ready` that checks the database
- [x] `make booking` starts the service against the local Postgres; `make status` shows it
- [x] Service README updated (no more "state is lost on restart"); the API test starts the provider against `seatall_test` and resets it

**Done when:** a restart keeps reservations, and the SeatAll backend books and cancels against it with no code change.

### BK4 — Hardening

- [x] A credential on every call except the health probes (header `X-Service-Key` = `BOOKING_API_KEY`, constant-time comparison; the service refuses to start outside local without it). Cloud Run identity tokens are added at deploy time (BK7)
- [x] Debug reset and state endpoints answer 404 when `BOOKING_ENV` is `prod`; CORS only for origins in `BOOKING_CORS_ORIGINS` (none by default)
- [x] `POST /v1/internal/expire-holds` runs the hold-expiry sweep (for a scheduler; safe to call from several places)
- [x] Request logging with a request id; no personal data in logs

**Done when:** a call without the credential gets `401`, and nothing destructive is reachable in production mode.

### BK5 — SeatAll integration

- [x] SeatAll migration `0005`: the new `bookings` columns from the data model (`end_at`, `confirmed_at`, `cancelled_at`, `cancellation_fee_cents`, `currency`, `deposit_cents`, `provider_slot_id`, `provider_status`, `last_synced_at`, `special_requests`)
- [x] `booking_flow` stores them; the provider client sends the credential
- [x] `GET /v1/reservations/{id}/events` on the provider; SeatAll **reconciles** (reads the reservation when the plan is viewed or worked on and `last_synced_at` is over 5 minutes old)
- [x] **Venue-cancel demo endpoint** (guarded by a `BOOKING_DEMO_TOOLS` switch so it can be on for the judges and off elsewhere): the venue cancels, SeatAll marks the booking `cancelled` (`by_venue`), the plan returns to `planning` with its options kept, the group is notified, and the agent offers to replan
- [x] Docs: `DATA_MODEL.md` updated for the new columns

**Done when:** cancelling a reservation directly at the provider makes SeatAll notice, tell the group, and replan, shown in a test and live with Gemini.

### BK6 — Acceptance

- [x] End-to-end scenarios against the real service on Postgres: book; **restart the booking service and cancel** (the old failure mode); double-tap the confirm; slot vanishes; venue cancels then replan; two booking-service processes against one database (concurrency)
- [x] Booking-related QA re-run live and logged in `QA_TEST_PLAN.md` (booking, restart then cancel, venue cancels then replan). Scenario B and the group-chat steps of A and TEST_001 are left to the team's own S10 run: BK did not touch those paths

**Done when:** all rows pass and are logged.

### BK7 — Deploy (needs your GCP approval)

- [ ] Dockerfile for the booking service; Cloud Run service that is **private** (only the backend's service account may call it); Cloud SQL attached; secrets from Secret Manager
- [ ] Backend deployed alongside with **CPU always allocated** (its agent runs after the response and its live-chat listener runs in the background)
- [ ] Smoke test through the deployed URLs; roll back plan documented

I will prepare the files and commands and wait for your explicit go before touching GCP.

### BK8 — Demo readiness

- [ ] One command resets demo data (database seed and booking reset) and re-seeds the four testers' accounts
- [ ] A rehearsal with the four testers on the deployed system, an hour before, using the exact demo script
- [ ] A one-page runbook: start and stop, reset, what to do if Gemini or Google Places is slow, and a local fallback
- [ ] The demo script lists the moments that show the agent: planning with merged preferences, a vote, the two-step booking, the venue cancelling and the agent replanning

## 5. Testing strategy

| Level | What | Where |
|---|---|---|
| Unit and schema | Constraints, permissions, migrations | `apps/fake_booking/tests` on `seatall_test` |
| Service | The ported 35 tests plus invariants and concurrency | same |
| Integration | SeatAll backend against the real service (booking, cancel, restart, venue-cancel) | `apps/api/tests/db` |
| Acceptance | QA scenarios and TEST_001, logged | `QA_TEST_PLAN.md` section 7 |
| Live | Real Gemini on the key scenarios | manual, logged in the commit message |

## 6. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Rewriting `store.py` changes behavior subtly | Booking or cancel misbehaves | Port the existing tests unchanged first; compare responses; Alberto reviews |
| Capacity bugs under concurrency | Overbooking | Row locks, status-guarded transitions, invariant and two-process tests |
| Two migration histories on one database | Order mistakes | Separate version tables; `make migrate` runs both in a fixed order; a test checks both are at head |
| Small Cloud SQL connection limit with two services | Connection errors | Pool of 3 per service; check with the two-process test |
| Stale data before the demo | Judges see no tables | Registration tops up slots (D2); reset and rehearse |
| A second service to deploy and secure | More to go wrong on demo day | Private by IAM; one rehearsal; local fallback documented |

## 7. Not doing

Real payments or deposits, real restaurant integrations, native mobile apps, a high-availability database, multi-region, a separate database instance for the booking service, and the personal-data cleanup job and refused-attempt logging (D6, D7).
