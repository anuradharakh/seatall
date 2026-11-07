# Muse v2: one sender, a fuller format, shown on its own: plan

**Status:** plan written 2026-11-03 (Alberto). M1–M5 committed (branch `feature/muse-v2`); tested live from the real Muse 2026-11-04 (4 events, all corroborated). Four steps, one local commit each, each stops for "approved, commit".
Hosting on Cloud Run comes after, as its own step, and needs Anu's approval (it changes GCP).

## What changes and why

Until now, each test user had their own webhook URL, and Muse sent short posts that we parsed with a regex. Muse events
were kept `unconfirmed` while the Muse side was being changed. Three things change now:

1. **One sender.** One Muse account collects the events and sends them all. There are no per-user URLs.
2. **A fuller format.** Muse sends structured JSON with the fields our events table has: end time, address,
   neighborhood, price, image and a summary.
3. **Muse events show on their own.** They are `corroborated`, not `unconfirmed`.

## Decisions (2026-11-03)

| Topic | Decision |
|---|---|
| Where the token goes | In the URL: Muse posts to `/v1/inbox/<token>`. We accept that the token shows up in Cloud Run's request logs. The `Authorization: Bearer <token>` route stays, so we can switch later without a server change. |
| The token | One secret, `MUSE_WEBHOOK_TOKEN`: `apps/events/.env` locally, Secret Manager in prod (read through `app/secrets.get_secret`, like the other keys). It must be long and random. |
| Who sent it | Every delivery is stored under one fixed sender, `muse`. |
| Removed | `scripts/muse_show_urls.py`, the per-user tokens and the `events.muse_tokens` table. |
| Confidence | Muse events are `corroborated`. They rank one notch below official listings and don't show the "unconfirmed, check the link" warning. Confidence only goes up (`store._confidence`), so a Muse event becomes `official` when SeatGeek or Choose Chicago list the same event (an official Luma or Grok listing does the same). Grok-only events from X posts stay `unconfirmed` and keep the warning. |
| Old rows | The local per-user rows (`user_001`–`user_004`) stay in `events.muse_events`. They get the new confidence on the next compile. New rows use `muse`, and the compile merges an old row and a new row for the same event into one event. |

## The format Muse sends (v1)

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

| Field | Required | Rule |
|---|---|---|
| `title` | yes | 2–200 characters |
| `source_url` | yes, to be shown | https. Without it the event is stored but never shown. |
| `starts_at` or `start_date` | yes | ISO 8601. A time without an offset is Chicago time. A date only means an all-day event. |
| `category` | no | One of `music`, `comedy_theatre`, `food_drink`, `festival_celebration`, `arts_culture`, `sports`, `social` (and `family`, kept only when `EVENTS_SCOPE=friends_family`). Missing means it is guessed from the title. The old `tech` / `ai` values are still accepted and also mean "guess from the title". |
| `id` | no | Muse's own id. When present, it decides what counts as a duplicate; otherwise title + date do. |
| `ends_at` | no | Dropped if it is before `starts_at` |
| `venue`, `address`, `neighborhood` | no | Trimmed to 120 / 200 / 120 characters |
| `lat`, `lng` | no | Both or neither. An event more than 30 miles from the Loop is dropped. |
| `price_text`, `is_free` | no | `price_text` is free text, such as "Free entry" or "$15 cover" |
| `image_url` | no | https |
| `summary` | no | Trimmed to 280 characters. Without one, the card says "Shared from instagram". |
| `source_platform` | no | `instagram`, `threads`, `facebook`, `x`, `luma`, `eventbrite`, `website`, `other` |

Unknown fields are still rejected. An event with a misspelled field is counted in the reply's `invalid_events` (with the
field and the reason), so the Muse side sees the mistake. Plain text and other JSON are still accepted, as a fallback, through the old extractor.

**What still never shows** (the same rules as every other source): events starting before tomorrow, work events (founders,
panels, networking, AI meetups and so on; `scope.py`), `other` events, and events with no https link. Muse should leave these out.

## Steps

### M1. This plan (docs only)
`docs/events/MUSE_V2_PLAN.md`. Commit `docs(events): Muse v2 plan: one sender, fuller format, corroborated`.

### M2. One secret, one sender
- `app/sources/muse/settings.py`: read `MUSE_WEBHOOK_TOKEN` through `get_secret`. Remove `INTERNAL_USERS`. Add `SENDER = "muse"`.
- `webhook/main.py`: check the token with `hmac.compare_digest`. A missing token or one shorter than 32 characters means
  every inbox call answers 503 `not_configured` (and logs it), never "open to anyone". Keep both routes (URL token and Bearer).
  The reply drops `user`.
- `app/sources/muse/store.py`: remove the token functions (`issue_token`, `import_token`, `save_token_hash`,
  `user_for_token`, `revoke_token`, `users_with_tokens`).
- Migration `0009_drop_muse_tokens` (the downgrade recreates the empty table). Delete `scripts/muse_show_urls.py`.
- `.env.example`: `MUSE_WEBHOOK_TOKEN=` with how to generate one: `python -c "import secrets; print(secrets.token_urlsafe(32))"` (43 characters).
- Makefile `webhook` help text: no more `muse_show_urls`.
- Tests: the right token in the URL and as Bearer works; a wrong, missing or short token is rejected and its body isn't kept;
  a missing secret gives 503; every row's `user_ref` is `muse`; `test_schema.py` no longer lists `muse_tokens`.

### M3. The new format
- `extraction/base.py`: our categories (`tech` / `ai` still accepted), the new optional fields with their limits, the wider
  `source_platform` list, `version` allowed at the top level (`payload.py`).
- `store.py`: `event_id` uses `muse|id:<id>` when Muse sends an id, otherwise `muse|title|date` as before.
  A re-send with a stored `id` **replaces** that row (decided while building, 2026-11-03: a corrected time or title must
  not be lost); without an id a re-send is still skipped. `landing_row` keeps every field in `raw`. No new columns in
  `muse_events`: the existing ones stay as the quick view.
- The reply adds `events_updated` and `invalid_details` (index, field, rule broken; no values echoed). A platform we
  don't list becomes `other` instead of refusing the event (it is only a label).
- Tests: a full v1 event lands with every field; a misspelled field, a category not ours, `lat` without `lng`, a non-http
  image and a bad `ends_at` are each refused and named; an `id` re-send updates the row; the same id twice in one body
  counts once; the old `tech` / `ai` and the old format still work.

### M4. Compile and confidence
- `app/sources/muse/__init__.py` (`normalize`): pass `ends_at`, `address`, `neighborhood`, `lat` / `lng`, `price_text`, `is_free`,
  `image_url` and `summary` through to the event. Confidence `corroborated`. Keep a category from the
  list, otherwise guess it from the title.
- No change in `apps/api`: `events_search` already treats everything except `unconfirmed` as confirmed (no caution,
  confidence score 0.7). An API test proves a Muse-only event comes back without the caution.
- Tests (events): a Muse-only event compiles as `corroborated`; the same event on SeatGeek makes it `official`; a Grok event from an X post stays
  `unconfirmed`; an old `user_001` row becomes `corroborated` after a compile.
- Locally: `make compile`, then check `SELECT confidence, count(*) FROM events.seatall_events WHERE 'muse' = ANY(sources) GROUP BY 1`.

### M5. Docs
- Rewrite the Muse README (one secret, the v1 format, the reply, curl examples).
- `DESIGN.md` (hardening line), `ARCHITECTURE.md` line on confidence, `TESTING.md` (how to test Muse now),
  `EVENTS_IMPLEMENTATION_PLAN.md` (H2 replaced, M rows added), and the repo `CLAUDE.md` events line if it changes.
  M5 may be folded into M2–M4 if each step updates its own docs (working agreement point 6); if so, M5 is just the README.

## After this plan

- **Hosting on Cloud Run** instead of ngrok (planned in `MUSE_HOSTING_PLAN.md`, 2026-11-06: a bucket pulled locally until Cloud SQL): one public HTTPS address that doesn't change, so Muse is set up once.
  It scales to zero, reads `MUSE_WEBHOOK_TOKEN` from Secret Manager, and connects to Cloud SQL like the API. It needs
  Anu's approval and comes with the database work (Cloud SQL).
- Locally until then: `make webhook` plus ngrok (or Cloudflare Tunnel) for a test from the real Muse.
