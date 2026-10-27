"""Save what a source said into its own landing table (schema `events`), one row per event, typed + raw JSON.

The compile step rebuilds `seatall_events` from these rows, so nothing has to be fetched twice. A later fetch of
the same event updates its row and bumps `last_seen_at`; `first_seen_at` never changes.
"""

import json

from sqlalchemy import Engine, text

# The columns each landing table accepts (the whitelist keeps table and column names out of user data).
COLUMNS = {
    "seatgeek_events": ["event_id", "title", "short_title", "type", "taxonomies", "status", "start_at", "time_tbd", "timezone", "url",
                        "image_url", "venue_name", "address", "city", "state", "lat", "lng", "performers", "popularity", "score",
                        "lowest_price", "average_price", "highest_price", "raw"],
    "chicago_events": ["event_id", "site_id", "slug", "title", "start_at", "end_at", "all_day", "timezone", "cost_text", "is_free",
                       "price_min_cents", "categories", "venue_name", "address", "city", "zip", "website", "listing_url", "image_url", "raw"],
    "grok_events": ["event_id", "title", "category", "start_at", "all_day", "venue_name", "neighborhood", "price_text", "is_free", "url",
                    "post_url", "poster_handle", "link", "confirmed", "cited", "raw"],
    "luma_events": ["event_id", "title", "url", "cover_url", "start_at", "end_at", "timezone", "location_type", "venue_name", "address",
                    "address_hidden", "neighborhood", "city", "region", "lat", "lng", "google_place_id", "hosts", "guest_count", "is_free",
                    "price_cents", "currency", "price_text", "sold_out", "spots_remaining", "approval_required", "queries", "raw"],
    "muse_events": ["event_id", "delivery_id", "user_ref", "title", "category", "start_at", "venue_name", "city", "source_platform",
                    "source_url", "raw"],
}


def save_source_rows(engine: Engine, table: str, rows: list[dict], run_id: str | None = None) -> dict:
    """Upsert landing rows in one transaction. Returns {"new": n, "updated": m}."""
    if table not in COLUMNS:
        raise ValueError(f"unknown landing table {table!r}")
    allowed, counts = set(COLUMNS[table]), {"new": 0, "updated": 0}
    with engine.begin() as conn:
        for row in rows:
            unknown = set(row) - allowed
            if unknown:
                raise ValueError(f"{table} has no column(s) {sorted(unknown)}")
            cols = list(row)
            values = {c: (json.dumps(row[c], default=str) if c == "raw" else row[c]) for c in cols}
            placeholders = [f"CAST(:{c} AS jsonb)" if c == "raw" else f":{c}" for c in cols]
            updates = [f"{c} = EXCLUDED.{c}" for c in cols if c != "event_id"] + ["last_seen_at = now()", "run_id = EXCLUDED.run_id"]
            sql = (f"INSERT INTO events.{table} ({', '.join(cols)}, run_id) VALUES ({', '.join(placeholders)}, :run_id) "
                   f"ON CONFLICT (event_id) DO UPDATE SET {', '.join(updates)} RETURNING (xmax = 0)")
            inserted = conn.execute(text(sql), {**values, "run_id": run_id}).scalar_one()
            counts["new" if inserted else "updated"] += 1
    return counts
