"""An event the group picks becomes a plan option: voting works, the plan takes the event's time, nothing is bookable."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select, text

from app.agents.tools import book_reservation, cast_my_vote, choose_event, resolve_participants
from app.db.models import Plan, PlanOption
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.services import events_search
from scripts.seed import sid

ALBERTO = str(sid("user", "alberto"))     # organizer
BESTE = str(sid("user", "beste"))
CHAT = str(sid("group-chat", "dinner_duo"))


def _cfg(user, chat=CHAT):
    return {"configurable": {"user_id": user, "thread_id": chat}}


@pytest.fixture(scope="module")
def event_rows(test_db_url):
    admin = create_engine(test_db_url.replace("postgresql://", "postgresql+psycopg://", 1))
    with admin.connect() as c:
        if c.execute(text("SELECT to_regclass('events.seatall_events')")).scalar() is None:
            pytest.skip("events schema not in seatall_test: run `make test-events` once")
        if not c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'events_reader'")).first():
            pytest.skip("events_reader role missing: run `make test-events` once")
    reader = create_engine("postgresql+psycopg://events_reader:events_reader@localhost:5432/seatall_test")
    start = (datetime.now(timezone.utc) + timedelta(days=9)).replace(hour=1, minute=0, second=0, microsecond=0)
    ids = {}
    with admin.begin() as c:
        c.execute(text("DELETE FROM events.seatall_events"))
        for key, title, all_day, price in (("timed", "Harvest Fest", False, True), ("allday", "Open all day market", True, None)):
            ids[key] = str(c.execute(text(
                "INSERT INTO events.seatall_events (dedupe_key, title, category, start_at, all_day, venue_name, neighborhood, is_free, url, "
                "confidence, sources, source_count) VALUES (:k, :t, 'festival_celebration', :s, :a, 'Community Gardens', 'Austin', :f, "
                "'https://example.com/e', 'official', ARRAY['choose_chicago'], 1) RETURNING id"),
                {"k": key, "t": title, "s": start, "a": all_day, "f": price}).scalar_one())
    yield {"ids": ids, "reader": reader, "start": start}
    with admin.begin() as c:
        c.execute(text("DELETE FROM events.seatall_events"))
    reader.dispose()
    admin.dispose()


@pytest.fixture(scope="module")
def plan(seeded, event_rows):
    mp = pytest.MonkeyPatch()
    mp.setattr(events_search, "_engine", lambda: event_rows["reader"])
    resolve_participants.func(config=_cfg(ALBERTO), people_text="")
    yield event_rows
    mp.undo()


def _plan_id():
    with session_scope() as s:
        return str(s.scalar(select(Plan.id).where(Plan.thread_id == CHAT)))


def test_choosing_an_event_saves_an_option_sets_the_time_and_is_idempotent(plan):
    out = choose_event.func(event_id=plan["ids"]["timed"], config=_cfg(ALBERTO))
    assert out["done"] and out["event"] == "Harvest Fest" and out["tickets"] == "https://example.com/e" and "time_set" in out
    again = choose_event.func(event_id=plan["ids"]["timed"], config=_cfg(ALBERTO))
    assert again["option_id"] == out["option_id"] and "time_note" in again           # the plan has a time now: not moved
    with session_scope() as s:
        options = list(s.scalars(select(PlanOption).where(PlanOption.plan_id == uuid.UUID(_plan_id()), PlanOption.source == "events")))
        start = s.scalar(select(Plan.start_at).where(Plan.id == uuid.UUID(_plan_id())))
    assert len(options) == 1 and options[0].rank == 1 and options[0].snapshot["kind"] == "event"
    assert abs((start - plan["start"]).total_seconds()) < 1


def test_people_can_vote_for_the_event_and_the_plan_view_shows_tickets_not_book(plan):
    option_id = choose_event.func(event_id=plan["ids"]["timed"], config=_cfg(ALBERTO))["option_id"]
    assert cast_my_vote.func(option_id=option_id, config=_cfg(BESTE))["voted"]
    _, view = plan_store.get_plan_view(_plan_id(), ALBERTO)
    (event,) = [o for o in view["options"] if o["id"] == option_id]
    assert event["kind"] == "event" and event["link"] == "https://example.com/e" and event["place_id"] is None and "Austin" not in (event["when"] or "")
    assert option_id in view["votes"]["leading_option_ids"] and option_id not in view["book_option_ids"]   # leads, but is not bookable


def test_an_event_cannot_be_booked(plan):
    option_id = choose_event.func(event_id=plan["ids"]["timed"], config=_cfg(ALBERTO))["option_id"]
    out = book_reservation.func(option_id=option_id, config=_cfg(ALBERTO))
    assert not out.get("booked") and "event" in str(out).lower()


def test_an_event_with_no_listed_time_sets_none_and_an_unknown_event_is_refused(plan):
    out = choose_event.func(event_id=plan["ids"]["allday"], config=_cfg(ALBERTO))
    assert out["done"] and "time_note" in out
    assert choose_event.func(event_id=str(uuid.uuid4()), config=_cfg(ALBERTO))["done"] is False
    assert choose_event.func(event_id="not-an-id", config=_cfg(ALBERTO))["done"] is False


def test_an_event_can_be_picked_by_its_option_id_from_the_plan_block(plan):
    """A2 scenarios: a later message picks the event by the option_id the plan block shows (the search's event ids
    are gone from the trimmed transcript). Only this plan's event options count."""
    option_id = choose_event.func(event_id=plan["ids"]["timed"], config=_cfg(ALBERTO))["option_id"]
    again = choose_event.func(event_id=option_id, config=_cfg(BESTE))
    assert again["done"] and again["option_id"] == option_id and again["event"] == "Harvest Fest"
    other_chat = str(sid("group-chat", "veg_friends"))
    assert choose_event.func(event_id=option_id, config=_cfg(ALBERTO, other_chat))["done"] is False   # not that plan's option


def test_a_guests_pick_sends_the_events_time_to_the_organizer_as_a_suggestion(plan):
    from app.db.models import PlanSuggestion
    pid = uuid.UUID(_plan_id())
    with session_scope() as s:
        s.get(Plan, pid).start_at = None                                    # a plan with no time yet
    out = choose_event.func(event_id=plan["ids"]["timed"], config=_cfg(BESTE))     # Beste is a guest, Alberto organizes
    assert out["done"] and "sent to them as a suggestion" in out["time_note"]
    with session_scope() as s:
        assert s.get(Plan, pid).start_at is None                            # the time isn't set by a guest
        sug = s.scalar(select(PlanSuggestion).where(PlanSuggestion.plan_id == pid, PlanSuggestion.status == "open",
                                                    PlanSuggestion.kind == "time"))
        assert sug is not None and abs((sug.proposed_start_at - plan["start"]).total_seconds()) < 1
