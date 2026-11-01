"""search_events: the group's availability fit orders the events, the cards carry the match, and the options can be voted on."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select, text

from app.agents.runner import _places_from_tool
from app.agents.tools import resolve_participants, search_events
from app.chat.agent_runner import plan_options_card
from app.db.models import Plan, PlanOption
from app.db.session import session_scope
from app.persistence import availability as availability_store
from app.services import events_search
from scripts.seed import sid

ALBERTO = str(sid("user", "alberto"))
BESTE = str(sid("user", "beste"))
CHAT = str(sid("group-chat", "dinner_duo"))


def _cfg(user, chat=CHAT):
    return {"configurable": {"user_id": user, "thread_id": chat}}


@pytest.fixture(scope="module")
def world(test_db_url, seeded):
    admin = create_engine(test_db_url.replace("postgresql://", "postgresql+psycopg://", 1))
    with admin.connect() as c:
        if c.execute(text("SELECT to_regclass('events.seatall_events')")).scalar() is None:
            pytest.skip("events schema not in seatall_test: run `make test-events` once")
        if not c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'events_reader'")).first():
            pytest.skip("events_reader role missing: run `make test-events` once")
    reader = create_engine("postgresql+psycopg://events_reader:events_reader@localhost:5432/seatall_test")
    day = (datetime.now(timezone.utc) + timedelta(days=5)).replace(hour=0, minute=0, second=0, microsecond=0)
    early, late = day.replace(hour=23), day.replace(hour=23) + timedelta(days=1)      # 6pm and 6pm the next day, Chicago time (UTC-5/-6)
    with admin.begin() as c:
        c.execute(text("DELETE FROM events.seatall_events"))
        for key, title, start in (("busy", "One of them is busy", early), ("free", "Both are free", late)):
            c.execute(text(
                "INSERT INTO events.seatall_events (dedupe_key, title, category, start_at, end_at, venue_name, is_free, url, confidence, sources, source_count) "
                "VALUES (:k, :t, 'music', :s, :e, 'Green Mill', true, 'https://example.com/e', 'official', ARRAY['seatgeek'], 1)"),
                {"k": key, "t": title, "s": start, "e": start + timedelta(hours=2)})
    mp = pytest.MonkeyPatch()
    mp.setattr(events_search, "_engine", lambda: reader)
    mp.setattr(availability_store, "calendar_busy",
               lambda user, a, b: [(early, early + timedelta(hours=2))] if user == BESTE else [])      # calendars: only Beste has something on
    resolve_participants.func(config=_cfg(ALBERTO), people_text="Beste")
    yield
    mp.undo()
    with admin.begin() as c:
        c.execute(text("DELETE FROM events.seatall_events"))
    reader.dispose()
    admin.dispose()


def test_events_come_best_fit_first_with_counts_only(world):
    out = search_events.func(config=_cfg(ALBERTO))
    titles = [e["title"] for e in out["events"]]
    assert titles == ["Both are free", "One of them is busy"]
    best, worse = out["events"]
    assert best["group_match_score"] == 100 and best["fits"] == "2 of 2 free"
    assert worse["group_match_score"] == 50 and worse["fits"] == "1 of 2 free"
    assert "Beste" not in str(out) and "Alberto" not in str(out)                # never who


def test_the_cards_carry_the_match_and_an_option_id_so_people_can_vote(world):
    out = search_events.func(config=_cfg(ALBERTO))
    cards = _places_from_tool("search_events", out)
    assert [c["kind"] for c in cards] == ["event", "event"] and cards[0]["group_match_score"] == 100 and cards[0]["option_id"]
    assert cards[0]["link"] == "https://example.com/e" and cards[0]["is_free"] is True and cards[0]["fits"] == "2 of 2 free"
    with session_scope() as s:
        plan_id = str(s.scalar(select(Plan.id).where(Plan.thread_id == CHAT)))
        options = list(s.scalars(select(PlanOption).where(PlanOption.plan_id == uuid.UUID(plan_id), PlanOption.source == "events")))
    assert len(options) == 2 and {float(o.match_score) for o in options} == {100.0, 50.0}
    card = plan_options_card(plan_id)                                           # the chat rebuilds the same card from the plan
    event_cards = [v for v in card["venues"] if v.get("kind") == "event"]
    assert event_cards and all(v["link"] and v["when"] for v in event_cards) and event_cards[0]["group_match_score"] == 100.0


def test_a_search_again_does_not_duplicate_the_options(world):
    search_events.func(config=_cfg(ALBERTO))
    search_events.func(config=_cfg(ALBERTO))
    with session_scope() as s:
        plan_id = s.scalar(select(Plan.id).where(Plan.thread_id == CHAT))
        assert len(list(s.scalars(select(PlanOption).where(PlanOption.plan_id == plan_id, PlanOption.source == "events")))) == 2
