> **Moved into `apps/events` (2026-10-27).** Luma is now one source of the events service. The Luma code lives in
> `app/sources/luma/` (`client.py`, `normalize.py`, `schemas.py`, `settings.py`, and the adapter in `__init__.py`); events are
> stored in `events.luma_events` (not schema `luma`) and compiled into `events.seatall_events` with the other sources.
> Commands (from `apps/events`, with its venv):
>
> ```bash
> python -m scripts.luma_authorize                 # sign in once as the SeatAll Luma account (browser); --status, --no-browser, --sign-out
> python -m scripts.luma_capture                   # record what Luma returns into tests/fixtures
> python -m app.ingest --source luma               # the sweep (10 queries x weekly windows), land, compile (or: make ingest SOURCE=luma)
> make compile                                     # rebuild seatall_events from the landing rows, no Luma calls
> ```
>
> Alberto's original text follows; where it says `scripts.luma_authorize`, `scripts.sync`, `scripts.luma_capture`, schema `luma`,
> `luma.sync_runs` or `luma_events`, read the commands and tables above (`events.ingest_runs` replaces `luma.sync_runs`).

# Luma events service

Finds upcoming public events on [Luma](https://luma.com) for SeatAll, through Luma's MCP server
(`https://mcp.luma.com`). It's read-only: it never creates, edits or registers for events. Like
`apps/fake_booking`, it stands alone first; SeatAll's agent is connected to it later.

Plan: `EV1` capture the real data, `EV2` keep the token across restarts, `EV3` normalize,
`EV3b` store the next month's events in Postgres, `EV4` HTTP API, `EV4b` Gemini picks,
`EV5` Makefile and docs.

## Auth

Luma has no API keys. It uses browser OAuth with a public Client ID Metadata Document (CIMD),
`LUMA_CLIENT_METADATA_URL` (see `.env.example`). One SeatAll Luma account signs in once in a
browser; users never see Luma.

The CIMD is hosted on GitHub Pages from the public repo `alberto-avila/luma-mcp-client`, at
`https://alberto-avila.github.io/luma-mcp-client/oauth/luma-client.json`. GitHub Pages on a
private repo (like this one) needs a paid plan, which is why it lives there. Its `client_id` must
be exactly that URL. If you change the callback port, change `redirect_uris` there too.

## Status: EV1 + EV3 + EV2 + EV3b

### EV3b: store the next month's events (`scripts/sync.py`, `app/store.py`)

Events are saved in Postgres, schema `luma`, owned by the role `luma_app` (no access to SeatAll's
`public`), with its own migrations in `migrations/`. Tables and rules: [DATA_MODEL.md](DATA_MODEL.md).

```powershell
# once (needs the Docker Postgres from the repo root: docker compose up -d)
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m scripts.setup_database     # role luma_app + schema luma
.\.venv\Scripts\python.exe -m alembic upgrade head       # tables (again after pulling new migrations)

.\.venv\Scripts\python.exe -m scripts.sync               # the 10 default queries, next 30 days, Chicago
.\.venv\Scripts\python.exe -m scripts.sync --query jazz --days 14
```

- **Why a sweep.** Luma returns at most 10 events per search, by relevance. The sync searches
  each query (`SYNC_QUERIES` in `app/config.py`: live music, comedy, food, wine, art, dance party,
  run club, tech, film, wellness) in each 7-day window: 50 searches, 1 s apart.
- **Each event once.** A later sync updates the event (guests, sold out, price), adds its query to
  `queries` and sets `last_seen_at`. `first_seen_at` never changes.
- **History is kept.** Nothing is deleted, not past events and not events a sync didn't find.
- **Each run is logged** in `luma.sync_runs`: `ok`, `partial` (some searches failed, the rest are
  saved) or `failed` (all failed, or not signed in: run `scripts.luma_authorize`).
- **Tests:** `tests/test_sync.py` runs on `seatall_test` (schema `luma`) with Luma replaced by the
  recorded fixtures. `pytest -q` needs the Docker Postgres running.

### EV2: sign in once (`scripts/authorize.py`)

```powershell
.\.venv\Scripts\python.exe -m scripts.luma_authorize                # browser: sign in as SeatAll, Authorize
.\.venv\Scripts\python.exe -m scripts.luma_authorize --no-browser   # prints the link for a private window
.\.venv\Scripts\python.exe -m scripts.luma_authorize --status       # signed in? (never prints the token)
.\.venv\Scripts\python.exe -m scripts.luma_authorize --sign-out
```

**How it works:**
- **Which account gets the token.** Luma gives it to whichever account the browser is signed in
  to. `authorize` always starts fresh, then prints the name of the account it got; check that it
  says SeatAll.
- **Where it's kept.** The sign-in is saved under `LUMA_TOKEN_DIR`, by default
  `apps/events/.luma_tokens/`, which is git-ignored.
- **After that, no browser.** Everything connects without one (`connect()`, `capture.py`, and
  later the API). FastMCP renews the 24 h access token with the refresh token and saves it again.
- **When it can't sign in.** If renewing fails or nothing is saved, `connect()` raises
  `LumaNotAuthorized` ("run scripts.luma_authorize"). It never opens a browser and never hangs.
  Network failures raise `LumaUnavailable`.
- **Read-only.** Only `search_events` and `get_self` (the name check) can be called. Any other
  tool raises `PermissionError` before it reaches Luma.
- **Keep the token private.** It can act as the SeatAll Luma account. Before Cloud Run it moves
  to Postgres, encrypted like the Google Calendar tokens.

### EV3: normalize (`app/normalize.py`, `app/schemas.py`)

`to_search_result(result, after=, before=, now=, limit=)` turns a raw `search_events` result
into a `SearchResult {resolved_location, events: [LumaEvent]}`. A `LumaEvent` is the
`plan_options.snapshot` format for `source='luma'` (see `docs/DATA_MODEL.md`):

```
source="luma", event_id, title, url, cover_url, start_at, end_at (UTC), timezone, location_type,
venue_name, address, address_hidden, neighborhood, city, region, lat, lng, google_place_id,
hosts, guest_count, is_free, price_cents, currency, price_text, sold_out, spots_remaining,
approval_required
```

**Rules:**
- Fields Luma didn't give are `None`, never guessed.
- A hidden address stays hidden (`address_hidden: true`, with no address or coordinates).
- A missing price with `is_free: false` is unknown (`price_text: None`), not free.
- Events are kept only if they're upcoming and inside `[after, before)`. Each appears once,
  soonest first, at most 10.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q      # offline, on the recorded fixtures
```

### EV1: capture what Luma returns

```powershell
cd apps/events
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.luma_authorize      # once (EV2)
.\.venv\Scripts\python.exe -m scripts.luma_capture        # uses the saved sign-in
```

This writes `tests/fixtures/luma_tools.json` and `tests/fixtures/luma_search_<query>.json` (the
arguments sent and the raw result). Look the files over before committing them: they should hold
public event data only.

### What Luma returns (captured 2026-10-21)

- **`search_events`** takes `query` (required), `location` (free text, geocoded by Luma) **or**
  `latitude`/`longitude`, and `after`/`before` (filter on start time). It returns **one ranked page
  of at most 10 events**, with no pagination, ranked by relevance rather than date.
- **The result is JSON inside a text block** (`content[0].text`); `structured_content` is empty.
  Its shape is `{resolved_location, entries: [...]}`. `resolved_location` shows how Luma read the
  place; it can also return nearby towns (e.g. "Justice, IL" for Chicago).
- **Each entry has:** `api_id` (`evt-…`), `name`, `url` (`https://luma.com/…`), `cover_url`,
  `start_at`/`end_at` (UTC), `timezone`, `location_type`, `geo_address_info`, `hosts` (`[{api_id, name}]`),
  `calendar`, `guest_count`, `visibility` and `ticket_info`.
- **`ticket_info`** holds `price {cents, currency}` (or null), `is_free`, `is_sold_out`,
  `spots_remaining`, `require_approval` and `is_near_capacity`.
- **`geo_address_info.mode`** is `shown` or `obfuscated`.
  - `shown` gives a full address, coordinates and the **Google `place_id`**.
  - `obfuscated` gives only the city and neighborhood; Luma shows the address after registering.
- **Relevance is loose:** "food" also returns a Linux user group. That's why the Gemini step exists.
- **The token** comes with a refresh token and lasts 24 h (`expires_in=86400`).
- **The token is not read-only.** `scope` is empty, so it can call every tool the account can
  (create_event, invite_guests, create_blast, …). The service calls only a fixed allowlist
  (`luma_client.ALLOWED_TOOLS`). Use a dedicated SeatAll Luma account, not a personal one.

## How a Luma event gets its category (2026-11-02)

Luma gives no category, so `luma_category()` in `__init__.py` picks one:

1. **Work events are `other`** (the scope filter drops them): found by the `tech` query even once (`WORK_QUERIES`), or work words
   (`scope.is_work`: founders, VC, alumni, panel, AI, ...) in the title, the hosts or the Luma calendar it is listed on.
2. **Else the title's own words** (`map_category`), because Luma's search is loose (`art` also finds founder panels).
3. **Else the most specific query that found it** (`QUERY_ORDER`: comedy, jazz, concert, live music, film, run club, wine, food,
   dance party, art), not the first in alphabetical order. `wellness` names no category; `run club` is `social`.

`python -m app.category_report` scores the rules on 72 hand-labelled events from the first live run
(`tests/fixtures/luma_category_labels.json`): 56 right (19 with the old rule), 9 work events still kept, 2 good events dropped.
The misses it lists are what a model would have to fix (step L2 in `docs/events/LUMA_CATEGORY_PLAN.md`).

## Where the sign-in is saved

Locally: files under `.luma_tokens` (git-ignored). On Cloud Run (no durable disk): `LUMA_TOKEN_STORE=gcp` keeps it in the
Secret Manager secret `LUMA_OAUTH` (`token_store.py`); FastMCP renews the access token and each renewal is written back as a new
version. Do the browser sign-in once on a laptop with `LUMA_TOKEN_STORE=gcp python -m scripts.luma_authorize`. Creating the secret
and granting the job's service account Secret Accessor and Secret Version Adder is a GCP change that needs approval.
