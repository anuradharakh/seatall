"""Event embeddings and mood search, with a fake embedder (bag of words, no network)."""

import hashlib
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import embed, retrieval
from app.mood import find
from app.embed import DIMENSIONS, event_text, fill, literal, normalize


class FakeEmbedder:
    """Each word lights up a few fixed slots, so texts that share words are close together."""
    model = "fake-embedding"

    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        self.calls += 1
        out = []
        for t in texts:
            v = [0.0] * DIMENSIONS
            for w in t.lower().replace(".", " ").replace(",", " ").split():
                for k in range(3):
                    v[int(hashlib.sha1(f"{w}{k}".encode()).hexdigest(), 16) % DIMENSIONS] += 1.0
            out.append(normalize(v))
        return out


@pytest.fixture
def db(events_db):
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))
    yield events_db
    with events_db.begin() as c:
        c.execute(text("TRUNCATE events.seatall_events, events.ingest_runs CASCADE"))


def add(db, title, summary=None, category="music", venue="Green Mill", days=3, **over):
    start = datetime.now(timezone.utc).replace(hour=1, minute=0, second=0, microsecond=0) + timedelta(days=days)
    row = {"dedupe_key": f"{title}|{venue}|{start.date()}", "title": title, "category": category, "start_at": start, "venue_name": venue,
           "summary": summary, "url": "https://x.example/e", "confidence": "official", **over}
    with db.begin() as c:
        c.execute(text(f"INSERT INTO events.seatall_events ({', '.join(row)}) VALUES ({', '.join(':' + k for k in row)})"), row)


def q(db, sql, **p):
    with db.connect() as c:
        return c.execute(text(sql), p).mappings().all()


def test_the_text_that_is_embedded_describes_the_feel_not_dates_or_links():
    t = event_text({"title": "Trivia Night", "category": "social", "summary": "Weekly pub trivia.", "venue_name": "Beat Kitchen",
                    "neighborhood": "Roscoe Village", "is_free": True, "price_text": "Free"})
    assert t == "Trivia Night. social get-together. Weekly pub trivia. At Beat Kitchen, Roscoe Village. Free."
    assert "https" not in t and event_text({"title": "X", "category": "music"}) == "X. music."


def test_fill_embeds_new_events_once_and_again_only_when_the_text_changes(db):
    add(db, "Jazz night", "Cozy candlelit jazz")
    add(db, "Pub trivia", "Loud team trivia", category="social")
    fake = FakeEmbedder()
    assert fill(db, fake) == {"embedded": 2, "unchanged": 0}
    row = q(db, "SELECT embedding_model, embedded_at, embedding IS NOT NULL AS has FROM events.seatall_events LIMIT 1")[0]
    assert row["has"] and row["embedding_model"] == "fake-embedding" and row["embedded_at"] is not None
    assert fill(db, fake) == {"embedded": 0, "unchanged": 2} and fake.calls == 1                 # nothing changed: no call
    with db.begin() as c:
        c.execute(text("UPDATE events.seatall_events SET summary = 'Cozy jazz and cocktails' WHERE title = 'Jazz night'"))
    assert fill(db, fake) == {"embedded": 1, "unchanged": 1}
    other = FakeEmbedder()
    other.model = "other-model"
    assert fill(db, other)["embedded"] == 2                                                       # a new model re-embeds everything


def test_a_vector_without_its_model_is_refused_by_the_table(db):
    add(db, "Jazz night")
    with pytest.raises(Exception, match="ck_seatall_events_embedding_meta"):
        with db.begin() as c:
            c.execute(text("UPDATE events.seatall_events SET embedding = CAST(:v AS public.vector)"), {"v": literal([1.0] + [0.0] * (DIMENSIONS - 1))})


def test_a_mood_ranks_by_meaning_and_the_filters_still_hold(db):
    add(db, "Candlelit jazz and wine", "cozy romantic candlelit evening", category="music", days=3)
    add(db, "Metal mosh pit", "loud aggressive headbanging crowd", category="music", days=3, venue="Metro")
    add(db, "Cozy wine tasting", "cozy romantic evening with wine", category="food_drink", days=4, venue="Vino")
    add(db, "Free cozy reading", "cozy romantic candlelit reading", category="arts_culture", days=5, is_free=True, venue="Library")
    add(db, "Unconfirmed cozy thing", "cozy romantic candlelit", days=3, confidence="unconfirmed", venue="Somewhere")
    fake = FakeEmbedder()
    fill(db, fake)

    top = find(db, fake, "cozy romantic candlelit evening", days=10)
    titles = [r["title"] for r in top]
    assert titles.index("Candlelit jazz and wine") < titles.index("Metal mosh pit") and "Unconfirmed cozy thing" not in titles     # confidence filter
    assert top[0]["similarity"] is not None and top[0]["similarity"] >= top[-1]["similarity"]
    assert [r["title"] for r in find(db, fake, "cozy romantic candlelit evening", days=10, free_only=True)] == ["Free cozy reading"]
    assert "Unconfirmed cozy thing" in [r["title"] for r in find(db, fake, "cozy romantic candlelit", days=10, min_confidence="unconfirmed")]


def test_events_without_a_vector_are_neither_rewarded_nor_hidden_by_a_mood(db):
    add(db, "Candlelit jazz", "cozy romantic candlelit")
    add(db, "Brand new event", "not embedded yet", venue="Elsewhere")
    fake = FakeEmbedder()
    fill(db, fake, limit=1)                                                                        # only one gets a vector
    assert {r["title"] for r in find(db, fake, "cozy romantic candlelit", days=10)} == {"Candlelit jazz", "Brand new event"}


def test_searching_without_a_mood_is_unchanged(db):
    add(db, "Jazz night")
    (row,) = retrieval.search(db, retrieval.Query(start=date.today(), end=date.today() + timedelta(days=10), not_before=date.today() + timedelta(days=1)))
    assert row["title"] == "Jazz night" and row["similarity"] is None
