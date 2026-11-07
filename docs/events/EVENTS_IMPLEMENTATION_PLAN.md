# Events: implementation plan (providers + database)

**Status:** plan written 2026-10-19; executed step by step, one local commit per step (nothing pushed). Design and reasons: [`DESIGN.md`](./DESIGN.md). Checklist across the whole feature: [`STEPS.md`](./STEPS.md). Tick a step here when its commit lands.

Order: **Grok first**, then retrieval, then the other two providers, then embeddings and the events search endpoint (no A2A). Every step ends with tests passing (no network, no keys) and a commit; steps that need a key or a permission say so and stop there.

## 1. Database schema (schema `events`, role `events_app`)

Own schema, own role, own Alembic version table (like the booking service). The role has `search_path = events, public` (so the `vector` type resolves) and no grants on SeatAll's tables.

### `events.events` (one row per real-world event)
| Column | Type | Rules |
|---|---|---|
| `id` | uuid PK | `gen_random_uuid()` |
| `dedupe_key` | text, unique | normalized title + venue + local date |
| `title` | text | not null, 1 to 200 chars |
| `category` | text | `food_drink`, `music`, `comedy_theatre`, `festival_celebration`, `arts_culture`, `family`, `sports`, `other` |
| `start_at`, `end_at` | timestamptz | start not null; `end_at >= start_at` |
| `all_day` | boolean | default false |
| `timezone` | text | default `America/Chicago` |
| `venue_name`, `address`, `neighborhood` | text | nullable |
| `lat`, `lng` | double precision | nullable; lat -90..90, lng -180..180; both or neither |
| `price_text` | text | nullable, as the source wrote it |
| `price_min_cents` | integer | nullable, `>= 0` |
| `is_free` | boolean | null = unknown |
| `url` | text | not null, must start with `https://` |
| `image_url` | text | nullable, `https://` only |
| `summary` | text | nullable, at most 280 chars |
| `confidence` | text | `official`, `corroborated`, `unconfirmed` |
| `status` | text | `active` (default), `cancelled`, `past` |
| `series_key` | text | nullable; groups recurring days of one exhibit |
| `embedding` | vector(768) | nullable; Vertex `text-embedding-005` (Step 8) |
| `search_text` | tsvector | generated from title, venue and summary |
| `first_seen`, `last_seen`, `created_at`, `updated_at` | timestamptz | default now() |

Indexes: `start_at`; `category`; `(lat, lng)`; `status`; GIN on `search_text`; HNSW on `embedding` (cosine).

### `events.event_sources` (which provider saw it)
`id` uuid PK · `event_id` uuid → `events.events` ON DELETE CASCADE · `source` (`grok`, `seatgeek`, `choose_chicago`) · `source_id` text · `source_url` text (`https://`) · `raw` jsonb · `fetched_at` timestamptz. Unique (`source`, `source_id`); index on `event_id`.

### `events.ingest_runs`
`id` uuid PK · `source` · `window_start`, `window_end` date · `started_at`, `finished_at` timestamptz · `fetched`, `inserted`, `updated`, `skipped` integer · `estimated_cost_usd` numeric · `error` text.

## 2. The adapter contract (same for all providers)

```python
class Adapter(Protocol):
    name: str                                            # "grok" | "seatgeek" | "choose_chicago"
    def fetch(self, window: Window) -> list[RawItem]: ...        # network lives only here
    def normalize(self, item: RawItem) -> Event | None: ...     # pure; None = drop it
```

`Event` is a validated model (title, category, start/end, venue, lat/lng, price, url, confidence, source ids, raw). `normalize` is pure and unit-tested on recorded responses; `fetch` is the only code that touches the network and is tested with a fake HTTP layer. Merge and upsert are shared (Step 3), so a provider only maps its own fields.

## 2b. Scope: fun for friends

Every provider's events pass `app/scope.py` at ingest (see `DESIGN.md` section 1b): music, comedy and theatre, food and drink, festivals and celebrations, arts and culture, sports are kept; professional events, classes, civic and religious events, kids-only programs and `other` are dropped; `EVENTS_SCOPE` = `friends` (default) | `friends_family` | `all`. Geography: events with coordinates more than `EVENTS_RADIUS_MILES` (default 30) from the Loop are dropped in every mode. Dates: only tomorrow onwards (Chicago); events over before then are dropped at ingest and stored ones that have passed are deleted at the next ingest.

## 3. Providers

| | Grok (first) | SeatGeek | Choose Chicago |
|---|---|---|---|
| Needs | `XAI_API_KEY` (in Secret Manager, pulled to `apps/events/.env`); prepaid credit | `SEATGEEK_CLIENT_ID`; read the API terms first | Permission from Choose Chicago (email); no key |
| Call | `POST api.x.ai/v1/responses` with `x_search` only by default (`from_date`, `to_date`, optional `allowed_x_handles` up to 20; `GROK_TOOLS=x,web` adds `web_search`); strict JSON array out | Events search for Chicago in the window, `client_id` parameter | `GET /wp-json/tribe/events/v1/events?start_date&end_date&per_page&page` |
| Confidence | `official` if the URL is an organizer, venue or ticket page also in the citations; `unconfirmed` if only an X post; `corroborated` after a merge with another source | `official` | `official` |
| Fields | title, category, start, venue, neighbourhood, price text, free flag, url, source (x/web) | title, datetime, venue and coordinates, price range, url | title, start/end, venue, cost text (Free), categories, url, image |
| Drop rules | no `https` url; url not in citations; start outside the window; no title | cancelled/postponed; outside Chicago | past; hidden from listings; outside Chicago |
| Specific rules | spend cap and cooldown; two calls (this month from today, next month), at most 25 events per call, no calls at question time; whole-day dates only; decode and strip text | store only if the terms allow, else short expiry | collapse recurring daily rows into one series; decode HTML entities; at most hourly, polite delay |
| Cost | about $0.10 to $0.40 per call (to be measured), two calls per ingest | free | free |
| Done when | `make ingest SOURCE=grok` fills the table | same | same |

Provider failure handling (all three): timeouts of 30 s (Grok 240 s), one retry on 5xx, a 429 stops the run and records it, an empty answer is not an error, nothing partial is half-saved (one transaction per batch), and every run writes an `ingest_runs` row.

## 4. Steps (one commit each)

| # | Step | Needs | Gate (done when) |
|---|---|---|---|
| 1 | **Events skeleton**: `apps/events` (own venv, requirements, `app/config.py`, `app/db.py`), `scripts/setup_database.py` (role + schema, `search_path`), Makefile targets (`scout-venv`, `test-scout`, `migrate` also sets up events, `ingest`), `.gitignore` check | db-up | `make test-scout` runs; role and schema created on `seatall` and `seatall_test` |
| 2 | **Migration 0001**: the three tables, constraints and indexes above, reversible | db-up | upgrade and downgrade work on `seatall_test`; schema tests prove every constraint (bad category, non-https url, lat without lng, end before start, duplicate source id) |
| 3 | **Event model, normalize helpers, merge and upsert**: entity decoding, markup stripping, caps, category mapping, `dedupe_key`, field priority, series, confidence rules, `ingest_runs`, `store.upsert_events` | db-up | unit tests for normalize and dedupe; DB tests: re-running the same batch is idempotent, two sources merge into one event with two `event_sources` |
| 4 | **Grok adapter + `make ingest SOURCE=grok`**: request builder, response parser (text, citations), cited-https filter, spend cap, cooldown; tests on recorded and fake responses | none to build; the live run needs the key | adapter tests pass with no network; **live run** (key pulled): probe numbers recorded in `SPIKE.md` and a first real ingest |
| 5 | **Retrieval module**: hard filters (window, distance, free, category, confidence, status), full-text rank, score (soon, distance, confidence, free), diversity pick; golden queries (about 20) with a recall-at-6 report | db-up | golden queries pass on a seeded `seatall_test`; no LLM, no network |
| 6 | **SeatGeek adapter** | terms read, key pulled | adapter tests pass on recorded responses; live ingest for one week |
| 7 | **Choose Chicago adapter** | permission (or local demo only, tell Anu) | adapter tests pass; recurring rows collapse; live ingest |
| 8 | **Embeddings at ingest**, semantic re-rank (Vertex `text-embedding-005`, tests inject a fake `embed`) | Google login for live | semantic golden queries improve or match recall; falls back to full-text without embeddings |
| 9 | **Events search endpoint** (`GET /v1/events/search` over the retrieval module; reads only the stored events, no provider calls, no A2A) | none | FastAPI test-client tests: key required, parameter limits, empty result |
| 10 | **SeatAll side**: `search_events` tool, options and cards (see `STEPS.md` steps 5 and 6) | Anu's approval to merge on `master` | per `STEPS.md` |

Rules for every step: tests pass first; `git status` and a diff summary are shown; one commit with a Conventional Commit message ending `Plan step: S17b` and the co-author line; update this table and `STEPS.md` in the same commit; no push; no GCP changes; no keys, real emails or raw API responses with personal data in git.

## 5. Stop points (where I will stop and ask)

- Step 4 live run needs your Google login for Application Default Credentials (`gcloud auth application-default login`, project set, Secret Accessor on `XAI_API_KEY`); the service reads the key from Secret Manager, no `.env` needed. Also credit on the xAI account.
- Step 6 needs the SeatGeek terms read (storing data) before any live call.
- Step 7 needs Choose Chicago's permission, or an explicit local-demo-only decision.
- Anything touching GCP (Secret Manager access for teammates, Cloud Run, Cloud SQL) needs separate approval.

## 6. Status

| Step | Status |
|---|---|
| 1 Skeleton | done (local commit) |
| 2 Migration | done (local commit) |
| 3 Model, merge, upsert | done (local commit) |
| 4 Grok adapter | done and live-tested on 2026-10-19 (small run: 3 events saved; open run $1.13, see SPIKE.md 0.4c-d); a real batch needs the curated account list |
| 5 Retrieval | done (local commit; 10 golden queries, recall@6 = 100%) |
| 6 SeatGeek | done and live-tested on 2026-10-19 (46 events in the table, one call per kind); **storage terms still to be read** |
| 7 Choose Chicago | done and live-tested on 2026-10-19 (129 events in the table, 20 s between requests); **permission still to be requested** |
| 8 Embeddings | not started |
| 9 Events search endpoint (HTTP, no A2A) | not started |
| 10 SeatAll side | not started |


## 7. Branch `events` (2026-10-27): the six-source layout

Decided with Anu: folder `apps/events`; one landing table per source plus the compiled `seatall_events`; Luma and Muse data move into the `events` schema. Branch `events` is built on `origin/master` (our work replayed as two commits, Alberto's Luma commits cherry-picked with his authorship, `apps/muse_webhook` copied with credit). Steps on this branch, one local commit each:

| # | Step | Status |
|---|---|---|
| E1 | Branch `events`, our code + docs, Luma commits, Muse webhook | done |
| E2 | `app/adapters` renamed `app/sources` | done |
| E3 | Migration `0002`: `events` -> `seatall_events` (+ `sources`, `source_count`), source tables `luma_events`, `seatgeek_events`, `chicago_events`, `grok_events`, `muse_events` (each with raw JSON, run id and `seatall_event_id`), `ingest_runs` widened to five sources | done |
| E4 | Ingest + compile core: fetch, save to the source table, compile into `seatall_events` (`app/landing.py`, `app/compile.py`, `make compile`); migration `0003` drops `event_sources`. SeatGeek and Choose Chicago live-run through it (free) | done |
| E5 | Grok into `grok_events` (replayed the saved response; same pipeline) | done |
| E6 | Luma: Alberto's code moved (`git mv`, his history kept) to `app/sources/luma`; the sweep is the adapter's `fetch`, rows land in `events.luma_events`, his tests and recorded fixtures kept; `apps/luma_events`, its migration and its own tables are gone. **Live run waits for the SeatAll Luma sign-in** (`python -m scripts.luma_authorize`) | done in code |
| E7 | Muse: code moved (`git mv`) to `app/sources/muse` and `webhook/`; the webhook writes `events.muse_events` and the delivery log `events.muse_deliveries` (migration 0004), then compiles; events are `unconfirmed`, one row per user, merged into one compiled event; `apps/muse_webhook` and its JSON store are gone; `make webhook` | done |
| E8 | Cross-source dedupe (`app/match.py`, used by `store._find`): after the exact key, a listing from another source on the same Chicago day, at the same place (venue words, or within 150 m), with a similar title joins the existing event; a room inside a bigger venue needs a stronger title match; no venue = never matched; the same source is never merged by similarity. Compile order: Luma, Muse, SeatGeek, Choose Chicago, Grok. Golden pairs are real titles (Ron White, Nikki Glaser, Fire vs Orlando, House of Blues comedy ...). Live: 9 merged events of 229 | done |
| E8b | Grok prompt for what friends want: free things first (free entry, free food and drinks), then music, get-togethers, comedy and theatre, food and drink, festivals, arts, sports; asks for a mix (max 3 per venue), a `summary` line and short `price_text` like "Free entry, free pizza"; one call per month still, up to 40 events. New category `social` (meetups, trivia, game nights, run clubs; migration 0005). Not yet run live (about $1 a call) | done in code |
| E9 | Embeddings (mood search): `app/embed.py` embeds each event's feel-words (title, category, summary, venue, price; no dates, links or photos) with the moonshot mood board's model (`gemini-embedding-2-preview`, 768 dims, Vertex AI) into `seatall_events.embedding`; model id, text hash and time are stored with each vector (migration 0006), so only new or changed events are re-embedded (`make embed`). `Query.mood_vector` in `retrieval.py` ranks by meaning after the normal filters (`make mood Q="cozy date night"`, `make mood ARGS=--all`). Choose Chicago's own description now fills `summary`. First live run: 201 events embedded; the starter moods give sensible but unmeasured results, so **a labeled eval (as the moonshot requires) is still needed** before the app relies on it. One request per text: this model returns ONE vector for a list of texts | done |
| E10 | Docs and handoff: `docs/grok` renamed `docs/events`; DESIGN and ARCHITECTURE rewritten for the five-source layout; architecture diagram updated; read-only role `events_reader` (`scripts/setup_database.py` creates it, migration 0007 grants SELECT on `seatall_events` only; tests prove it can search, cannot write, and cannot see the source tables or the rest of the database); `EVENTS_READER_DATABASE_URL` in `.env.example` | done |
| H1 | Hardening: compile advisory lock (`compile.compile_lock`, wait `COMPILE_LOCK_WAIT_SECONDS`, test with a held lock and a thread) | done |
| H2 | Muse tokens: table `events.muse_tokens` (migration 0008) holding SHA-256 hashes, shown once at issue; `scripts.muse_show_urls` issues, `--rotate`, `--revoke`, `--status`, imports the old `data/tokens.json` once; the webhook checks the database | done, replaced by M2 |
| M2 | Muse, one sender (2026-11-03, `MUSE_V2_PLAN.md`): one secret `MUSE_WEBHOOK_TOKEN` (`.env` locally, Secret Manager in prod, read by `app.secrets`), in the URL or as Bearer, compared in constant time; missing or shorter than 32 characters = every call 503 `not_configured`; every delivery stored under `muse`; `scripts/muse_show_urls.py` removed, migration 0009 drops `events.muse_tokens`; old `user_001`–`user_004` rows kept | done |
| M3 | Muse format v1 (2026-11-03): `ExtractedEvent` takes our categories (old `tech` / `ai` kept), `id`, `ends_at`, `address`, `neighborhood`, `lat` + `lng`, `price_text`, `is_free`, `summary`, `image_url` and more platforms (unlisted = `other`); unknown fields still refused; a re-send with Muse's `id` replaces the row; reply adds `events_updated` and `invalid_details`. Compile does not read the new fields yet (M4) | done |
| M4 | Muse compile (2026-11-03): `MuseAdapter.normalize` passes `ends_at`, `address`, `neighborhood`, `lat` / `lng`, `price_text`, `is_free`, `image_url` and Muse's `summary` (else "Shared from <platform>"); a category of ours is kept, `other` / `tech` / `ai` / none are guessed from the title; confidence `corroborated` (no caution in `events_search`, which needed no change), `official` once a listing agrees; Grok X-only posts stay `unconfirmed`. Local dev data had no Muse rows (the old ones were only in the JSON store) | done |
| M5 | Muse README rewritten for v2: one secret, format v1 with an example, what never shows, the reply, curl with a v1 body, commands without `make` on Windows | done |
| G1 | Muse hosting (2026-11-06, `MUSE_HOSTING_PLAN.md`): `apps/events/Dockerfile` (python 3.11-slim, non-root, `PORT`, no access log) and an allowlist `.dockerignore` (no `.env`, Luma tokens, `data/` or tests in the image); checked with `docker run` against `seatall_test`: URL token and Bearer save, a re-send with an id updates, compiles as `corroborated`. Nothing in GCP | done |
| G2 | Muse bucket mode (2026-11-06): `MUSE_INBOX` = `db` (default, unchanged) or `gcs`; in `gcs` a checked delivery becomes `muse/inbox/<UTC time>-<id>.json` in `MUSE_INBOX_BUCKET` (`app/sources/muse/inbox.py`, never overwrites), answered 202 `queued` with `invalid_details`; a bucket failure 503 `storage_unavailable`; no database engine, refusals logged without the body, GET routes 404; settings read at start-up so a bad setup won't start. `google-cloud-storage` added. Tests: `tests/test_muse_inbox.py` (fake storage, no database) | done |
| G3 | `muse-pull` (2026-11-06, `scripts/muse_pull.py`, `make muse-pull`, `--dry-run`): bucket inbox → Postgres, oldest first, read with the day it was received, landed with `store.land` (shared with the webhook's db mode) keeping `received_at`, moved to `muse/done/`, one compile at the end (also after a stop); stops at the first error with that file left in the inbox. Tests: `tests/test_muse_pull.py` (fake bucket `tests/fake_storage.py`, test database), including webhook-queues-then-pull end to end | done |
| H3 | Luma sign-in: `LUMA_TOKEN_STORE=gcp` keeps it in Secret Manager secret `LUMA_OAUTH` (`luma/token_store.py`, fake-client tests); local default stays files. **Creating the secret and IAM needs approval; not done** | done in code |
| C1 | Chat: the `search_events` agent tool (text answer; same branch): `apps/api/app/services/events_search.py` reads `seatall_events` as `events_reader` (dates never before tomorrow, free, category, area, keywords, a mood by embedding; unconfirmed events shown with a caution; a run of days is one entry, at most 2 per venue), `tools.py`, a `tools.md` line and `things_to_do.md` updated, tests in `tests/db/test_events_search.py`. Events are links in the reply: not saved on the plan, no cards, no voting yet. Tried through the real agent on the dev data. Also: links with `&amp;` are unescaped | done |
| C2 | Chat, next four (2026-10-31): (1) the reply rule: every event with when, where, price and link, the source from `listed_by` only, links copied exactly (and tracking parameters removed from stored links); (2) `choose_event`: a picked event becomes a plan option (`plan_options.source = 'events'`, api migration 0010) with votes and RSVP, sets the plan's time from the event when the organizer speaks and the plan has none, is never bookable (the plan screen shows Get tickets, `book_option_ids` leaves it out, booking says so); (3) long-running exhibits rank lower unless asked for by name; (4) Moods: a mood's \"Find events with this mood\" request goes to the chat and the agent passes its words as `mood` (the moods are bundled pictures with vibe words, so the words are what we embed, not the pictures) | done |
| C3 | Event cards with a match from availability (2026-10-31): `search_events` checks how well the group's time fits each event (`plan_availability.fit`: calendars and entered times say who is free for the whole event, usual times count half, a run of days or an event with no listed time is scored on its best usual start; counts only, never who; no score when nobody's time is known), lists the best fit first, and saves the top 5 as plan options so the cards can be voted on. `EventCard` (`apps/mobile/src/components/EventCard.tsx`): a warm tile per category (no copyrighted photos), date badge, Free and match pills, venue, fit line, source and unconfirmed note, Vote and Get tickets; in the private and the group chat; event-specific quick replies; the reply text is now one short line per event | done |
| L1 | Luma categories (2026-11-02, `LUMA_CATEGORY_PLAN.md`): `luma_category()` drops work events (found by `tech`, or work words in the title, hosts or Luma calendar), then the title's words decide, then the most specific query (not the alphabet); `wellness` names no category, `run club` is `social`; `scope.py` drops founder / investor / alumni / panel / AI / industry-dinner / volunteering events for every source; `map_category` short words must start a word ("art" no longer matches "startup"). `python -m app.category_report` on 72 labelled events: 56 right (was 19). Local data: Luma 152 -> 98, Choose Chicago unchanged | done |


### Result of the first full run through the new pipeline (2026-10-27)
- Landing rows: `seatgeek_events` 108, `chicago_events` 300, `grok_events` 3 (`luma_events` and `muse_events` empty until E6/E7).
- Compiled `seatall_events` (27 Oct): 229 events (SeatGeek only 133, Choose Chicago only 84, both 9, Grok 3); Choose Chicago's daily repeats collapse (141 rows) and same-day showings fold into one event at the earliest time (12 rows).
- `make compile` rebuilds the compiled table from the landing rows with no fetching; a second run changes nothing. To rebuild from scratch use `DELETE FROM events.seatall_events` (never `TRUNCATE ... CASCADE`: it also empties every landing table).
- Look at the data locally: `make psql-events`, or any SQL client with `postgresql://events_app:events_app@localhost:5432/seatall` (schema `events`).
