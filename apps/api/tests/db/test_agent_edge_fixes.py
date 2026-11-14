"""Two gaps the agent edge-case scenarios found (2026-11-04):
- an event asked for by name that isn't on the list came back as the nearest other event, as if it were it: the search
  now says nothing matches the name;
- "same as last time" had nothing to go on (only the kinds of outing were known): the group's last places are in the
  plan block of a group chat and in recall_memory's group_habits.
No model, no events database.

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.agents import plan_context, tools
from app.db.models import Booking, Plan
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.services import events_search, rhythm
from app.social import service as social
from scripts.seed import sid

BESTE, ANU = str(sid("user", "beste")), str(sid("user", "anu"))


def _event(title, venue="Green Mill", summary=None):
    return {"id": str(uuid.uuid4()), "title": title, "venue": venue, "summary": summary, "when": "Sun Nov 8, 9:00 PM",
            "start_at": "2026-11-08T21:00:00-06:00", "end_at": None}


def test_an_event_is_about_its_keywords_by_title_summary_or_venue():
    assert events_search.mentions(_event("Acoustic Open Mic"), "Acoustic Open Mic")
    assert events_search.mentions(_event("Open Mic Night", summary="acoustic sets"), "acoustic open mic")
    assert events_search.mentions(_event("Late Jazz Set", venue="Green Mill"), "green mill")
    assert not events_search.mentions(_event("Late Jazz Set"), "Acoustic Open Mic")
    assert events_search.mentions(_event("Late Jazz Set"), "the show")          # no word that carries meaning


@pytest.fixture
def fake_search(monkeypatch):
    def use(events):
        monkeypatch.setattr(events_search, "search", lambda **kw: {"events": events, "window": {}})
    monkeypatch.setattr(tools, "_with_group_fit", lambda config, events: events)
    monkeypatch.setattr(plan_store, "record_event_options", lambda *a, **k: {})
    return use


def test_a_name_that_isnt_on_the_list_is_said_plainly(seeded, fake_search):
    cfg = {"configurable": {"user_id": BESTE, "thread_id": f"named-{uuid.uuid4().hex[:6]}"}}
    fake_search([_event("Late Jazz Set")])
    out = tools.search_events.func(keywords="Acoustic Open Mic", config=cfg)
    assert out["keywords_matched"] is False and 'Nothing on the events list matches "Acoustic Open Mic"' in out["message"]
    assert [e["title"] for e in out["events"]] == ["Late Jazz Set"]          # still offered, as something else on
    fake_search([_event("Acoustic Open Mic"), _event("Late Jazz Set")])
    assert "keywords_matched" not in tools.search_events.func(keywords="Acoustic Open Mic", config=cfg)
    assert "keywords_matched" not in tools.search_events.func(config=cfg)     # no name asked for


@pytest.fixture
def group_with_outings(seeded):
    """A group with three past outings: Aba (booked, a week ago), Beatrix (picked, two weeks ago), one never settled."""
    group = social.create_group(BESTE, f"Last outings {uuid.uuid4().hex[:6]}", [ANU])
    chat, gid = group["conversation_id"], uuid.UUID(group["id"])
    made = []
    for days, place, how in ((7, "Aba", "booked"), (14, "Beatrix", "chosen"), (3, None, "none")):
        thread = f"{chat}-{days}"
        plan_store.record_participants(thread, BESTE, group["id"], [BESTE, ANU])
        with session_scope() as s:
            plan = s.scalar(select(Plan).where(Plan.thread_id == thread))
            # 6:30 PM Chicago time on that day, so the test does not depend on daylight saving at the time it runs
            start = (datetime.now(ZoneInfo("America/Chicago")) - timedelta(days=days)).replace(hour=18, minute=30, second=0, microsecond=0).astimezone(timezone.utc)
            plan.start_at, plan.group_id, plan.status, plan.party_size = start, gid, "booked" if how == "booked" else "completed", 2
            if place:
                oid = plan_store.save_options(s, plan, [{"place_id": f"lo-{place}", "name": place, "group_match_score": 80,
                                                         "match_reasons": []}])[0]["option_id"]
                plan.selected_option_id = uuid.UUID(oid)
                if how == "booked":
                    s.add(Booking(plan_id=plan.id, option_id=uuid.UUID(oid), booked_by=uuid.UUID(BESTE), status="confirmed",
                                  start_at=start, party_size=2, booking_phone_e164="+13125550100",
                                  idempotency_key=f"lo-{uuid.uuid4().hex}", confirmation_number="SA-LAST01"))
        made.append(thread)
    return {"chat": chat, "group_id": gid}


def test_the_group_s_last_places_newest_first(group_with_outings):
    with session_scope() as s:
        went = rhythm.last_outings(s, group_with_outings["group_id"])
    assert [o["place"] for o in went] == ["Aba", "Beatrix"]                   # the one never settled is left out
    assert went[0]["party"] == 2 and went[0]["when"].endswith("6:30 PM")


def test_a_group_chat_s_plan_block_says_where_it_went_last(group_with_outings):
    block = plan_context.build(group_with_outings["chat"], None, BESTE)
    assert "Where this group went last" in block and "Aba, " in block and "Beatrix, " in block
    assert "never act on them, start a new plan" in block
    assert "Where this group went last" not in plan_context.build(f"private-{uuid.uuid4().hex[:6]}", None, BESTE)
