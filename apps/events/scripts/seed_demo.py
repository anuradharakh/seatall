"""Demo events for a local machine: `make seed-events` (docs/READINESS_PLAN.md D1).

A fresh database has no events, so "what's on", "Find events with this mood" and event plans find nothing until a real
`make ingest` runs (paid APIs, keys). This loads ~24 made-up Chicago events dated from a few days to four weeks after
today, saved the way real ones are (store.upsert_events), so the app and the agent have something to show. Every one
says "Demo listing" and links to example.org. No embeddings: a mood is matched by its words until `make embed` runs.

Local only: it refuses any database that isn't on this machine. `make compile` removes them again (no source rows
point at them); run `make seed-events` once more after it. Each run replaces the previous demo events (found by their
example.org links), so the dates move with today and there is only ever one set.
"""

from datetime import date, datetime, time, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.config import get_url
from app.db import get_engine
from app.events import Event
from app import store

CHI = ZoneInfo("America/Chicago")
NOTE = "Demo listing for local testing: not a real event."

# (days after today, hour (0 = all day), title, category, venue, neighborhood, lat, lng, price, free, days it runs)
DEMO = [
    (3, 19, "Jazz Trio Night", "music", "Green Mill", "Uptown", 41.9690, -87.6595, "$15", False, 0),
    (3, 20, "Stand-up Showcase", "comedy_theatre", "Laugh Factory", "Lakeview", 41.9417, -87.6537, "$20", False, 0),
    (4, 18, "Natural Wine Tasting", "food_drink", "Diversey Wine", "Logan Square", 41.9324, -87.7071, "$35", False, 0),
    (4, 0, "Holiday Makers Market", "festival_celebration", "Plumbers Hall", "West Town", 41.8919, -87.6642, None, True, 2),
    (5, 19, "Indie Rock Double Bill", "music", "Empty Bottle", "Ukrainian Village", 41.9003, -87.6866, "$18", False, 0),
    (6, 11, "Bottomless Brunch Club", "food_drink", "Lula Cafe", "Logan Square", 41.9277, -87.7066, "$45", False, 0),
    (6, 14, "Gallery Walk: New Painters", "arts_culture", "River North Galleries", "River North", 41.8932, -87.6340, None, True, 0),
    (7, 19, "Board Game Social", "social", "Dice Dojo", "Lincoln Square", 41.9681, -87.6880, "$5", False, 0),
    (8, 19, "Improv Jam", "comedy_theatre", "iO Theater", "Lincoln Park", 41.9132, -87.6528, "$12", False, 0),
    (9, 18, "Dumpling Making Class", "food_drink", "Chinatown Community Kitchen", "Chinatown", 41.8526, -87.6320, "$40", False, 0),
    (10, 19, "Acoustic Open Mic", "music", "Uncommon Ground", "Lakeview", 41.9478, -87.6588, None, True, 0),
    (11, 20, "Salsa Night with Live Band", "music", "Club 81 Too", "Pilsen", 41.8579, -87.6563, "$10", False, 0),
    (12, 12, "Architecture River Walk", "arts_culture", "Riverwalk at Michigan Ave", "The Loop", 41.8880, -87.6245, None, True, 0),
    (13, 17, "Bulls Watch Party", "sports", "Cleo's Bar", "West Town", 41.8964, -87.6787, None, True, 0),
    (13, 19, "Tasting Menu Pop-up", "food_drink", "Secret supper club", "West Loop", 41.8840, -87.6513, "$85", False, 0),
    (14, 10, "Farmers Market & Coffee", "food_drink", "Logan Square Farmers Market", "Logan Square", 41.9230, -87.7083, None, True, 0),
    (15, 19, "Chamber Music by Candlelight", "music", "Fourth Presbyterian Church", "Gold Coast", 41.8990, -87.6246, "$30", False, 0),
    (16, 19, "Trivia Night", "social", "Sheffield's", "Lakeview", 41.9380, -87.6537, None, True, 0),
    (18, 20, "Drag Brunch Encore", "comedy_theatre", "Kit Kat Lounge", "Boystown", 41.9420, -87.6491, "$25", False, 0),
    (19, 18, "Craft Beer Festival", "food_drink", "Navy Pier", "Streeterville", 41.8917, -87.6086, "$55", False, 0),
    (20, 0, "Winter Lights in the Park", "festival_celebration", "Lincoln Park Zoo", "Lincoln Park", 41.9211, -87.6340, None, True, 14),
    (22, 19, "Blues Night", "music", "Kingston Mines", "Lincoln Park", 41.9284, -87.6491, "$15", False, 0),
    (24, 18, "Pottery & Wine", "arts_culture", "Lillstreet Art Center", "Ravenswood", 41.9666, -87.6741, "$50", False, 0),
    (27, 19, "Run Club & Tacos", "social", "Big Star", "Wicker Park", 41.9097, -87.6773, None, True, 0),
]


def _local_only(url: str) -> None:
    host = urlparse(url.replace("postgresql+psycopg", "postgresql")).hostname or ""
    if host not in ("localhost", "127.0.0.1", "::1", ""):
        raise SystemExit(f"Refusing to load demo events into a database on {host!r}: local only.")


def demo_events(today: date) -> list[Event]:
    out = []
    for i, (days, hour, title, category, venue, area, lat, lng, price, free, runs) in enumerate(DEMO, start=1):
        day = today + timedelta(days=days)
        start = datetime.combine(day, time(hour or 0), tzinfo=CHI)
        end = datetime.combine(day + timedelta(days=runs), time(22), tzinfo=CHI) if runs else None
        out.append(Event(
            title=title, category=category, start_at=start, end_at=end, all_day=hour == 0, venue_name=venue,
            neighborhood=area, lat=lat, lng=lng, price_text=price, is_free=free, summary=NOTE,
            url=f"https://example.org/demo-events/{i}", confidence="official", source="grok", source_id=f"demo-{i}",
        ))
    return out


def main() -> None:
    _local_only(get_url("EVENTS_DATABASE_URL"))
    engine = get_engine()
    with engine.begin() as conn:
        old = conn.execute(text("DELETE FROM events.seatall_events WHERE url LIKE 'https://example.org/demo-events/%'")).rowcount
    counts = store.upsert_events(engine, demo_events(date.today()))
    with engine.begin() as conn:                  # say where they really come from: SeatAll reads this as "listed_by"
        conn.execute(text("UPDATE events.seatall_events SET sources = ARRAY['demo'] WHERE url LIKE 'https://example.org/demo-events/%'"))
    print(f"Demo events: {counts['inserted']} loaded (replacing {old}), from {date.today() + timedelta(days=3)} on.")


if __name__ == "__main__":
    main()
