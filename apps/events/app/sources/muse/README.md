# SeatAll Muse Webhook

A small FastAPI endpoint that SeatAll's **Meta Muse account can POST events to**
through Muse's webhook setting. SeatAll stores the events so we can
use them for outing planning. It runs on **port `8097`** and is meant to be
exposed through an **ngrok** public URL.

Muse's webhook payload format isn't documented, so this endpoint accepts
anything and keeps the raw body of every delivery. After Muse's first real
delivery, look at `/deliveries` (below) and tighten the parser to match.

## Run it

```bash
make db-up && make migrate       # from the repo root: the webhook writes to Postgres (schema events)
make webhook                     # :8097
```

In a second terminal, expose it. This needs a free ngrok account; run the
`add-authtoken` step once:

```bash
ngrok config add-authtoken <your token from dashboard.ngrok.com>
ngrok http 8097
```

ngrok prints a public URL like `https://abcd-1234.ngrok-free.app`. One Muse
account sends every event, so there is one webhook URL:

```text
https://abcd-1234.ngrok-free.app/v1/inbox/<MUSE_WEBHOOK_TOKEN>
```

Paste it into that Muse account's webhook setting. `MUSE_WEBHOOK_TOKEN` is set
in `apps/events/.env` locally and is the Secret Manager secret of the same name
in prod. Make one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
It must be at least 32 characters; without it every call answers 503. The URL
contains the secret, so treat it like a password. On ngrok's free plan the host
changes every time ngrok restarts; when it does, update Muse.

## Endpoints

| Method | Path                                 | Purpose                                             |
|--------|--------------------------------------|-----------------------------------------------------|
| POST   | `/v1/inbox/{token}`                  | Muse posts here (token in the URL)                  |
| POST   | `/v1/inbox`                          | Same, with `Authorization: Bearer <token>`          |
| GET    | `/v1/inbox/{token}/events`           | Events saved                                        |
| GET    | `/v1/inbox/{token}/deliveries`       | Raw deliveries (see Muse's real format)             |
| GET    | `/health`                            | Liveness check                                      |

Every data route needs the token. The interactive docs (`/docs`) are
turned off because the server is public.

### Accepted bodies

- **Plain text**, such as "Here are events Alberto saved: AI Builders Night
  at West Loop Innovation Hub, Oct 15, 6:30 PM ...". Events are pulled out
  with the regex extractor copied from `apps/archive/muse_inbound`.
- **JSON with text** in `text`, `message`, `content`, `body`, `prompt`, or
  `summary` (at any depth): handled the same way.
- **JSON with `events`** (format v1, the one Muse should send; a top-level
  `version` is allowed). Each object has `title` (required), `starts_at` or
  `start_date`, and `source_url` (https, or it is never shown). Optional:
  `id` (Muse's own), `category` (our categories: `music`, `comedy_theatre`,
  `food_drink`, `festival_celebration`, `arts_culture`, `sports`, `social`,
  `family`, `other`; the old `tech` / `ai` still work), `ends_at`, `venue`,
  `address`, `neighborhood`, `city`, `lat` + `lng` (both or neither),
  `price_text`, `is_free`, `summary`, `image_url`, `source_platform`
  (`instagram`, `threads`, `facebook`, `x`, `luma`, `eventbrite`, `website`,
  `other`; anything else becomes `other`). Times without an offset are
  Chicago time. Unknown fields are refused: the item is counted and skipped.
  The full field list and rules are in `docs/events/MUSE_V2_PLAN.md`.
- **Any other JSON**: all its string values are joined and extracted from.

The reply is JSON: `events_saved`, `events_updated` (a re-send with an `id`
already stored replaces that row), `duplicates_skipped` (no `id`, same title
and date as a stored event; or the same event twice in one body),
`invalid_events` (a count), `invalid_details` (for each refused item, its index
and the fields with the rule broken; values are never echoed), and
`saved_titles`. A body with no
recognizable events is still accepted and kept, so nothing Muse sends is lost.

Limits: 256 KB per body. Requests with a bad or missing token get 401; with no token configured, 503. They
are logged without their body.

## Test it with curl

```bash
curl -X POST "https://<ngrok-domain>/v1/inbox/<token>" -H "Content-Type: text/plain" \
  --data "AI Builders Night at West Loop Innovation Hub, Oct 15, 6:30 PM"
curl "https://<ngrok-domain>/v1/inbox/<token>/events"
```

## Data and secrets

Every delivery is stored under the one sender `muse` (rows from before, `user_001`–`user_004`, are kept). Events land in
`events.muse_events` and every delivery in `events.muse_deliveries` (raw body kept for accepted ones, never for rejected
ones); each delivery is then compiled into `events.seatall_events` as `corroborated` (shown without the "unconfirmed" caution; `official` once SeatGeek or Choose Chicago list the same event). To switch the URL off, change `MUSE_WEBHOOK_TOKEN` and restart the webhook.

## Tests

```bash
make test-events      # tests/test_muse_webhook.py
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
│   └── extraction/                 regex extractor (copied from apps/archive/muse_inbound)
└── tests/test_muse_webhook.py
```
