# SeatAll Muse Webhook

A small FastAPI endpoint that SeatAll's **Meta Muse account POSTs events to**
through Muse's webhook setting. One Muse account collects the events and
sends them all; SeatAll stores them, compiles them into `events.seatall_events`
and the agent can offer them as event cards. It runs on **port `8097`**:
behind ngrok locally, on Cloud Run later (not set up yet).

Muse should send **format v1** (JSON, below). Plain text and other JSON are
still accepted as a fallback, and the raw body of every delivery is kept, so
nothing Muse sends is lost. Plan and decisions: `docs/events/MUSE_V2_PLAN.md`.

## Run it

```bash
make db-up && make migrate       # from the repo root: the webhook writes to Postgres (schema events)
make webhook                     # :8097
```

Without `make` (Windows, PowerShell, from `apps/events`):

```powershell
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m uvicorn webhook.main:app --port 8097
```

The webhook needs one secret, `MUSE_WEBHOOK_TOKEN`: in `apps/events/.env`
locally, the Secret Manager secret of the same name in prod. Make one with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`. It must be at
least 32 characters; without it every call answers 503.

In a second terminal, expose it. This needs a free ngrok account; run the
`add-authtoken` step once:

```bash
ngrok config add-authtoken <your token from dashboard.ngrok.com>
ngrok http 8097
```

ngrok prints a public URL like `https://abcd-1234.ngrok-free.app`. Muse's
webhook URL is:

```text
https://abcd-1234.ngrok-free.app/v1/inbox/<MUSE_WEBHOOK_TOKEN>
```

The URL contains the secret, so treat it like a password. On ngrok's free plan
the host changes every time ngrok restarts; when it does, update Muse. To switch
the URL off, change `MUSE_WEBHOOK_TOKEN` and restart the webhook.

### In a container (the Cloud Run image)

`apps/events/Dockerfile` is the image Cloud Run will run (`docs/events/MUSE_HOSTING_PLAN.md`). It holds no keys:
`.dockerignore` lets in only the code, so `.env`, `.luma_tokens/` and `data/` never enter it. From the repo root:

```bash
docker build -t seatall-events apps/events
docker run --rm -p 8098:8080 -e MUSE_WEBHOOK_TOKEN=<token> -e EVENTS_SECRETS=env   -e EVENTS_DATABASE_URL=postgresql+psycopg://events_app:events_app@host.docker.internal:5432/seatall seatall-events
```

The container listens on `PORT` (8080, as on Cloud Run) and writes no access log, because the URL carries the token.

### Bucket mode (Cloud Run before Cloud SQL)

`MUSE_INBOX` says where a delivery goes: `db` (default, everything above) or `gcs`. In `gcs` mode the webhook has no
database: a delivery that passes the token and size checks is saved as `muse/inbox/<UTC time>-<id>.json` in the bucket
`MUSE_INBOX_BUCKET` and answered 202; `muse-pull` loads the files into Postgres later. Refusals go to the service log,
without their body. The service won't start with an unknown `MUSE_INBOX`, with `gcs` and no bucket, or without a
Google login. Plan: `docs/events/MUSE_HOSTING_PLAN.md`.

To load what's waiting into your local database (your own `gcloud auth application-default login`, with access to the
bucket; set `MUSE_INBOX_BUCKET` in `apps/events/.env` or pass `--bucket`):

```powershell
.venv\Scripts\python.exe -m scripts.muse_pull --dry-run    # list what's waiting (make muse-pull ARGS=--dry-run)
.venv\Scripts\python.exe -m scripts.muse_pull              # load it (make muse-pull)
```

Oldest first, each file is read and landed exactly as the webhook does in `db` mode (keeping the time Muse sent it),
then moved to `muse/done/`; one compile at the end. It stops at the first error and leaves that file in the inbox, so
running it again picks up where it stopped. Loading the same delivery twice adds no new events.

## Endpoints

| Method | Path                           | Purpose                                    |
|--------|--------------------------------|--------------------------------------------|
| POST   | `/v1/inbox/{token}`            | Muse posts here (token in the URL)         |
| POST   | `/v1/inbox`                    | Same, with `Authorization: Bearer <token>` |
| GET    | `/v1/inbox/{token}/events`     | Events saved                               |
| GET    | `/v1/inbox/{token}/deliveries` | Raw deliveries, newest last (`?limit=`, up to 100) |
| GET    | `/health`                      | Liveness check                             |

Every data route needs the token; in bucket mode the two GET routes answer 404 (there is no database). The interactive docs (`/docs`) are off
because the server is public. Limits: 256 KB per body. A bad or missing token
gets 401, no token configured gets 503; both are logged without their body.

## Format v1

```json
{"version": 1, "events": [{
  "id": "muse-123",
  "title": "Jazz at the Green Mill",
  "category": "music",
  "starts_at": "2026-11-14T19:30:00-06:00",
  "ends_at": "2026-11-14T22:00:00-06:00",
  "venue": "Green Mill",
  "address": "4802 N Broadway, Chicago, IL",
  "neighborhood": "Uptown",
  "lat": 41.9690, "lng": -87.6597,
  "price_text": "$15 cover",
  "is_free": false,
  "source_url": "https://...",
  "image_url": "https://...",
  "summary": "One or two sentences about the event.",
  "source_platform": "instagram"
}]}
```

- **Required:** `title`, `starts_at` (or `start_date` for an all-day event)
  and `source_url` (https; without it the event is stored but never shown).
- **`category`:** `music`, `comedy_theatre`, `food_drink`,
  `festival_celebration`, `arts_culture`, `sports`, `social` (and `family`,
  kept only when `EVENTS_SCOPE=friends_family`). Missing, `other`, or the old
  `tech` / `ai`: guessed from the title.
- **`id`:** Muse's own. A re-send with a stored `id` replaces that row (a
  corrected time is kept). Without an `id`, the same title and date is a
  duplicate and is skipped.
- **Times** without an offset are Chicago time. `lat` and `lng` go together.
- **`source_platform`:** `instagram`, `threads`, `facebook`, `x`, `luma`,
  `eventbrite`, `website`, `other`; anything else becomes `other`.
- **Unknown fields are refused:** that item is skipped and named in the reply.

Full field rules: `docs/events/MUSE_V2_PLAN.md`.

### What never shows in the app

The same rules as every other source: events starting before tomorrow, work
events (founders, investors, panels, networking, AI meetups and the like;
`app/scope.py`), `other` events, events without an https link, and events more
than 30 miles from the Loop. Muse should leave these out.

### Other bodies (fallback)

- **Plain text**, such as "AI Builders Night at West Loop Innovation Hub,
  Oct 15, 6:30 PM": events are pulled out with the regex extractor.
- **JSON with text** in `text`, `message`, `content`, `body`, `prompt` or
  `summary` (at any depth): handled the same way.
- **Any other JSON**: all its string values are joined and extracted from.

## The reply

```json
{"status": "received", "delivery_id": "...", "events_saved": 1, "events_updated": 0,
 "duplicates_skipped": 0, "invalid_events": 1,
 "invalid_details": [{"index": 1, "errors": [{"field": "venu", "message": "Extra inputs are not permitted"}]}],
 "saved_titles": ["Jazz at the Green Mill"], "message": "Saved 1 event(s), updated 0."}
```

In bucket mode the reply is 202 with `"status": "queued"`, `events_queued`, `queued_titles`, `invalid_events` and
`invalid_details`; new, updated and duplicate are told apart at the pull. If the bucket can't be written, the answer
is 503 `storage_unavailable`: the delivery was not kept, send it again.

`invalid_details` names the field and the rule broken for each refused item;
values are never echoed. A body with no recognizable events is still accepted
and kept.

## Test it with curl

```bash
curl -X POST "https://<ngrok-domain>/v1/inbox/<token>" -H "Content-Type: application/json" \
  --data '{"version": 1, "events": [{"title": "Jazz at the Green Mill", "category": "music",
           "starts_at": "2026-12-05T20:00:00", "venue": "Green Mill", "source_url": "https://www.greenmilljazz.com/"}]}'
curl "https://<ngrok-domain>/v1/inbox/<token>/events"
```

## Data

Every delivery is stored under the one sender `muse` (rows from before, one per
person `user_001`–`user_004`, are kept). Events land in `events.muse_events`
(every field Muse sent is in `raw`) and every delivery in
`events.muse_deliveries` (raw body kept for accepted ones, never for rejected
ones). Each delivery is then compiled into `events.seatall_events` as
`corroborated`: shown without the "unconfirmed" caution, one notch below an
official listing, and `official` once SeatGeek or Choose Chicago list the same
event. The compile does not embed: run `make embed` for mood search to find
new Muse events.

## Tests

```bash
make test-events      # tests/test_muse_webhook.py (webhook, format), test_muse_inbox.py (bucket mode), test_muse_pull.py, test_compile.py (Muse compile)
```

## Files

```text
apps/events/
├── webhook/main.py                 FastAPI app and routes (port 8097)
├── app/sources/muse/
│   ├── __init__.py                 MuseAdapter: stored event -> Event (corroborated)
│   ├── settings.py                 settings, the one token (MUSE_WEBHOOK_TOKEN)
│   ├── payload.py                  turns any body into events
│   ├── store.py                    muse_events / muse_deliveries in Postgres
│   ├── inbox.py                    the bucket inbox (MUSE_INBOX=gcs)
│   └── extraction/                 the format v1 model and the regex extractor (fallback)
├── scripts/muse_pull.py            muse-pull: the bucket into Postgres
└── tests/test_muse_webhook.py, test_muse_inbox.py, test_muse_pull.py (fake bucket: tests/fake_storage.py)
```
