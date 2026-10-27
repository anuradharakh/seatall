"""A fixed Chicago November, and the questions people ask of it (the golden queries).

`SEED` is what the table holds; `GOLDEN` is (name, query, titles that must be in the top 6, titles that must not).
Recall at 6 over the golden set is what we watch when ranking changes.
"""

from datetime import date, datetime, timedelta, timezone

from app.events import Event
from app.retrieval import Query

CHI = timezone(timedelta(hours=-6))
LOOP = (41.8819, -87.6278)
UPTOWN = (41.9689, -87.6598)


def ev(i, title, category, month_day, venue, lat, lng, *, hour=19, end=None, free=None, conf="official", series=None, price=None, source="grok"):
    m, d = month_day
    return Event(
        title=title, category=category, start_at=datetime(2026, m, d, hour, 0, tzinfo=CHI),
        end_at=None if end is None else datetime(2026, end[0], end[1], 22, 0, tzinfo=CHI), venue_name=venue,
        lat=lat, lng=lng, is_free=free, price_text=price, url=f"https://example.org/e{i}", confidence=conf,
        series_key=series, source=source, source_id=f"s{i}", all_day=hour == 0,
    )


SEED = [
    ev(1, "Trippie Redd: Non-Disclosure Agreement Tour", "music", (11, 5), "Aragon Ballroom", 41.9689, -87.6598, price="from $45"),
    ev(2, "KATSEYE", "music", (11, 5), "United Center", 41.8807, -87.6742, conf="unconfirmed"),
    ev(3, "Dave Matthews Band", "music", (11, 7), "United Center", 41.8807, -87.6742, conf="corroborated"),
    ev(4, "Dubbie & Friends", "music", (11, 13), "House of Blues Chicago", 41.8885, -87.6288, price="$15 GA"),
    ev(5, "Gnarls Barkley", "music", (11, 28), "House of Blues Chicago", 41.8885, -87.6288),
    ev(6, "The Palmer Squares", "music", (11, 28), "Beat Kitchen", 41.9380, -87.6753),
    ev(7, "Christkindlmarket Chicago", "festival_celebration", (11, 20), "Daley Plaza", 41.8837, -87.6298, hour=10, end=(12, 24), free=True),
    ev(8, "Christmas Tree Lighting Ceremony", "festival_celebration", (11, 20), "Millennium Park", 41.8826, -87.6226, free=True),
    ev(9, "Magnificent Mile Lights Festival", "festival_celebration", (11, 21), "Michigan Avenue", 41.8945, -87.6244, free=True),
    ev(10, "312 Comedy Festival", "comedy_theatre", (11, 5), "Various venues", None, None, end=(11, 15)),
    ev(11, "Jazz open mic night", "music", (11, 9), "Green Mill", 41.9690, -87.6595, free=True, conf="corroborated"),
    ev(12, "Festival of Wood and Barrel-Aged Beer", "food_drink", (11, 13), "Navy Pier", 41.8917, -87.6086, price="tickets"),
    ev(13, "Pop-up supper club", "food_drink", (11, 14), "Secret location", 41.9, -87.65, conf="unconfirmed"),
    ev(14, "South Side Health and Wellness Fest", "family", (11, 7), "8560 S. Cottage Grove", 41.7418, -87.6052, hour=10, free=True),
    ev(15, "Lightscape", "festival_celebration", (11, 13), "Chicago Botanic Garden", 42.1486, -87.7873, end=(12, 31), price="timed tickets"),
    ev(16, "Chicago Thanksgiving Parade", "festival_celebration", (11, 26), "State Street", 41.8819, -87.6278, hour=8, free=True),
    ev(17, "Randolph Street Market", "arts_culture", (11, 14), "Plumbers Hall", 41.8840, -87.6540, hour=10, series="rsm"),
    ev(18, "Randolph Street Market", "arts_culture", (11, 15), "Plumbers Hall", 41.8840, -87.6540, hour=10, series="rsm"),
    ev(19, "Jazz Showcase: Late Set", "music", (11, 12), "Green Mill", 41.9690, -87.6595, conf="official"),
    ev(20, "Blues Brothers Tribute", "music", (11, 12), "Green Mill", 41.9690, -87.6595, conf="official"),
]

NOV = (date(2026, 11, 1), date(2026, 11, 30))

GOLDEN = [
    ("free this weekend near the Loop", Query(date(2026, 11, 20), date(2026, 11, 22), *LOOP, radius_km=3, free_only=True),
     ["Christkindlmarket Chicago", "Christmas Tree Lighting Ceremony", "Magnificent Mile Lights Festival"], ["Lightscape", "KATSEYE"]),
    ("live music the first week", Query(date(2026, 11, 1), date(2026, 11, 7), categories=["music"]),
     ["Trippie Redd: Non-Disclosure Agreement Tour", "Dave Matthews Band"], ["KATSEYE", "Gnarls Barkley"]),
    ("comedy this month", Query(*NOV, categories=["comedy_theatre"]), ["312 Comedy Festival"], ["Dave Matthews Band"]),
    ("everything including unconfirmed", Query(date(2026, 11, 5), date(2026, 11, 5), min_confidence="unconfirmed"),
     ["KATSEYE", "Trippie Redd: Non-Disclosure Agreement Tour"], []),
    ("food and drink mid November", Query(date(2026, 11, 10), date(2026, 11, 16), categories=["food_drink"]),
     ["Festival of Wood and Barrel-Aged Beer"], ["Pop-up supper club"]),
    ("jazz this month", Query(*NOV, keywords=["jazz"], categories=["music"], limit=3),
     ["Jazz open mic night", "Jazz Showcase: Late Set"], ["Gnarls Barkley"]),
    ("music near Uptown", Query(*NOV, *UPTOWN, radius_km=2, categories=["music"]),
     ["Trippie Redd: Non-Disclosure Agreement Tour", "Jazz open mic night"], ["Beat Kitchen", "The Palmer Squares", "Gnarls Barkley"]),
    ("what is still running in early December", Query(date(2026, 12, 1), date(2026, 12, 7)),
     ["Christkindlmarket Chicago", "Lightscape"], ["Trippie Redd: Non-Disclosure Agreement Tour"]),
    ("family event on a Saturday", Query(date(2026, 11, 7), date(2026, 11, 7), categories=["family"], free_only=True),
     ["South Side Health and Wellness Fest"], []),
    ("Thanksgiving week", Query(date(2026, 11, 23), date(2026, 11, 29)), ["Chicago Thanksgiving Parade"], ["Christmas Tree Lighting Ceremony"]),
]
