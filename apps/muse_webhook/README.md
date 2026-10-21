# SeatAll Muse Webhook

A small FastAPI endpoint that a user's **Meta Muse agent can POST events to**
through Muse's webhook setting. SeatAll stores the events per user so we can
use them for outing planning. It runs on **port `8097`** and is meant to be
exposed through an **ngrok** public URL.

Muse's webhook payload format isn't documented, so this endpoint accepts
anything and keeps the raw body of every delivery. After Muse's first real
delivery, look at `/deliveries` (below) and tighten the parser to match.

## Run it

```bash
cd apps/muse_webhook
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn main:app --port 8097
```

In a second terminal, expose it. This needs a free ngrok account; run the
`add-authtoken` step once:

```bash
ngrok config add-authtoken <your token from dashboard.ngrok.com>
ngrok http 8097
```

ngrok prints a public URL like `https://abcd-1234.ngrok-free.app`. Print each
user's webhook URL with:

```bash
python show_urls.py https://abcd-1234.ngrok-free.app
```

Paste a user's URL into **that user's** Muse webhook setting. Each URL
contains a secret token that identifies the user, so treat it like a
password. On ngrok's free plan the URL changes every time ngrok restarts;
when it does, rerun `show_urls.py` and update Muse.

## Endpoints

| Method | Path                                 | Purpose                                             |
|--------|--------------------------------------|-----------------------------------------------------|
| POST   | `/v1/inbox/{token}`                  | Muse posts here (token in the URL)                  |
| POST   | `/v1/inbox`                          | Same, with `Authorization: Bearer <token>`          |
| GET    | `/v1/inbox/{token}/events`           | Events saved for that user                          |
| GET    | `/v1/inbox/{token}/deliveries`       | Raw deliveries for that user (see Muse's real format) |
| GET    | `/health`                            | Liveness check                                      |

Every data route needs a user's token. The interactive docs (`/docs`) are
turned off because the server is public.

### Accepted bodies

- **Plain text**, such as "Here are events Alberto saved: AI Builders Night
  at West Loop Innovation Hub, Oct 15, 6:30 PM ...". Events are pulled out
  with the regex extractor copied from `apps/archive/muse_inbound`.
- **JSON with text** in `text`, `message`, `content`, `body`, `prompt`, or
  `summary` (at any depth): handled the same way.
- **JSON with `events`**: a list of objects with `title` (required),
  `category` (tech/ai/music/other), `start_date`, `starts_at` (ISO 8601; no
  offset means Chicago time), `venue`, `city`, `source_platform`, and
  `source_url`. Invalid items are counted and skipped.
- **Any other JSON**: all its string values are joined and extracted from.

The reply is JSON: `events_saved`, `duplicates_skipped` (same title and
date as a stored event), `invalid_events`, and `saved_titles`. A body with no
recognizable events is still accepted and kept, so nothing Muse sends is lost.

Limits: 256 KB per body. Requests with a bad or missing token get 401. They
are logged without their body.

## Test it with curl

```bash
curl -X POST "https://<ngrok-domain>/v1/inbox/<token>" -H "Content-Type: text/plain" \
  --data "AI Builders Night at West Loop Innovation Hub, Oct 15, 6:30 PM"
curl "https://<ngrok-domain>/v1/inbox/<token>/events"
```

## Data and secrets

Everything lives in `data/` (gitignored): `tokens.json` (the four user
tokens, created on first run) and `store.json` (events plus every delivery's
raw body). To revoke a URL, delete that user's entry from `tokens.json` and
restart; a new token is generated.

## Tests

```bash
pytest
```

## Files

```text
apps/muse_webhook/
├── main.py           FastAPI app and routes
├── show_urls.py      prints each user's webhook URL
├── app/
│   ├── config.py     settings, test users, token generation
│   ├── payload.py    turns any body into events
│   ├── store.py      JSON store and delivery log
│   └── extraction/   regex extractor (copied from apps/archive/muse_inbound)
└── tests/
```
