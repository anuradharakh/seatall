# Luma events service: data model

Schema `luma` in the shared Postgres database (`seatall` locally, Cloud SQL later), owned by the
role `luma_app`. That role has no access to `public`, so SeatAll and this service can't read each
other's tables (same setup as the booking service's schema `booking`). Migrations are in
`migrations/` with their own version table, `luma.alembic_version`.

`scripts/sync.py` fills it: every query in `app/config.py` (`SYNC_QUERIES`) in every 7-day window
over the next 30 days, in Chicago. Luma's data is public event data only.

## `luma.events`: one row per Luma event

The columns from `event_id` to `approval_required` are the `LumaEvent` fields (`app/schemas.py`) one
for one, with the same rules: what Luma didn't give is `NULL`, a hidden address stays hidden.

| Column | Type | Required | Description |
|---|---|---|---|
| `event_id` | text | PK | Luma `api_id`, `evt-…` |
| `title`, `url` | text | Yes | |
| `cover_url`, `timezone`, `location_type` | text | No | `location_type`: `offline` / `online` |
| `start_at` | timestamptz | Yes | UTC |
| `end_at` | timestamptz | No | UTC |
| `venue_name`, `address`, `neighborhood`, `city`, `region`, `google_place_id` | text | No | `address` and `google_place_id` only when Luma shows the address |
| `address_hidden` | boolean | Yes (default false) | Luma shows the address only after registering. CHECK: hidden → `address`, `lat`, `lng` are NULL |
| `lat`, `lng` | double precision | No | |
| `hosts` | text[] | Yes (default `{}`) | Host names |
| `guest_count`, `spots_remaining`, `price_cents` | integer | No | |
| `is_free`, `sold_out`, `approval_required` | boolean | No | `NULL` = Luma didn't say |
| `currency`, `price_text` | text | No | `price_text`: "Free", "$20", …; `NULL` = unknown, not free |
| `queries` | text[] | Yes (default `{}`) | Every sync query that found it, sorted (GIN index: "events found by `comedy`") |
| `raw` | jsonb | Yes | Luma's last entry for it, so events can be re-normalized without calling Luma |
| `first_seen_at` | timestamptz | Yes | First sync that found it; never changes |
| `last_seen_at` | timestamptz | Yes | Last sync that found it |
| `last_run_id` | bigint | No | FK → `sync_runs` (set null) |

Indexes: `start_at`; `(city, start_at)`; `google_place_id` (where set); GIN on `queries`.

**Updates.** A later sync that finds the event updates every Luma field (guests, sold out, spots
left and price change), adds its query to `queries`, sets `last_seen_at` and `last_run_id`.

**History.** Nothing is deleted. Past events stay (`start_at` in the past). An event a sync doesn't
find also stays: Luma's ranking is loose, so missing from one top 10 doesn't mean cancelled. Use
`start_at >= now()` for upcoming and a recent `last_seen_at` for "still listed".

## `luma.sync_runs`: one row per sync

| Column | Type | Required | Description |
|---|---|---|---|
| `run_id` | bigserial | PK | |
| `started_at` | timestamptz | Yes (default `now()`) | |
| `finished_at` | timestamptz | No | `NULL` while running |
| `city` | text | Yes | `Chicago` |
| `window_start`, `window_end` | timestamptz | Yes | Events starting in `[window_start, window_end)`, UTC midnights. CHECK: end > start |
| `queries` | text[] | Yes | The queries searched |
| `calls`, `failed_calls` | integer | Yes (default 0) | Searches made, and how many Luma answered with an error |
| `events_seen`, `events_new` | integer | Yes (default 0) | Distinct events found, and how many weren't stored before |
| `status` | text | Yes (default `running`) | `running` / `ok` / `partial` (some searches failed; the rest are saved) / `failed` (all failed, or no sign-in) |
| `error` | text | No | Why a run failed, e.g. "LumaNotAuthorized: … Run: python -m scripts.authorize" |

## Later

- SeatAll copies an event into `plan_options` (`source = 'luma'`, `external_id = event_id`) when a
  group picks it (S17, `docs/DATA_MODEL.md`). It reads events through this service's HTTP API
  (EV4), never these tables.
- The saved Luma sign-in moves from `.luma_tokens/` into this schema, encrypted, before Cloud Run.
