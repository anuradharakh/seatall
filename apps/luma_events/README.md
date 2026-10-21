# Luma events service

Finds upcoming public events on [Luma](https://luma.com) for SeatAll, through Luma's MCP server
(`https://mcp.luma.com`). It's read-only: it never creates, edits or registers for events. Like
`apps/fake_booking`, it stands alone first; SeatAll's agent is connected to it later.

Plan: `EV1` capture the real data, `EV2` keep the token across restarts, `EV3` normalize,
`EV4` HTTP API, `EV4b` Gemini picks, `EV5` Makefile and docs.

## Auth

Luma has no API keys. It uses browser OAuth with a public Client ID Metadata Document (CIMD),
`LUMA_CLIENT_METADATA_URL` (see `.env.example`). One SeatAll Luma account signs in once in a
browser; users never see Luma.

The CIMD is hosted on GitHub Pages from the public repo `alberto-avila/luma-mcp-client`, at
`https://alberto-avila.github.io/luma-mcp-client/oauth/luma-client.json`. GitHub Pages on a
private repo (like this one) needs a paid plan, which is why it lives there. Its `client_id` must
be exactly that URL. If you change the callback port, change `redirect_uris` there too.

## Status: EV1 + EV3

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
cd apps/luma_events
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.capture        # browser opens: sign in to Luma, Authorize
```

This writes `tests/fixtures/luma_tools.json` and `tests/fixtures/luma_search_<query>.json` (the
arguments sent and the raw result). It also prints whether the token has a refresh token. Look
the files over before committing them: they should hold public event data only.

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
  (`search_events`, later `get_event`). Use a dedicated SeatAll Luma account, not a personal one.
