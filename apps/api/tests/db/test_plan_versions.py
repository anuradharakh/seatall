"""S15d gate: the chat and the web editor change the same plan without silently overwriting each other.

Run with local Postgres up:  make test-db
"""

import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import _guarded, rank_venues, resolve_participants, update_plan_details
from app.db.models import Notification, Plan, PlanParticipant
from app.db.session import session_scope
from app.persistence.votes import cast_vote
from scripts.seed import sid

ANU, BESTE, MINHAE, DIEGO = (str(sid("user", h)) for h in ("anu", "beste", "minhae", "diego"))
TEAM = str(sid("group-chat", "seatall_team"))
CFG = lambda u: {"configurable": {"user_id": u, "thread_id": TEAM}}


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def plan(seeded):
    resolve_participants.func(config=CFG(ANU), people_text="")
    option = rank_venues.func(venues=[{"place_id": "v-1", "name": "Alpha", "address": "1 A St"}], config=CFG(ANU))["ranked_venues"][0]["option_id"]
    with session_scope() as s:
        return {"id": str(s.scalar(select(Plan.id).where(Plan.thread_id == TEAM))), "option": option}


def version(client, plan):
    return client.get(f"/api/plans/{plan['id']}", params={"user_id": ANU}).json()["version"]


def patch(client, plan, user, changes, expected=None):
    body = {"changes": changes, **({"expected_version": expected} if expected is not None else {})}
    return client.patch(f"/api/plans/{plan['id']}", params={"user_id": user}, json=body)


def set_area(plan, area, user):
    """The plan's area rules (plan_edits.set_area: anyone in the plan, a version bump), as the agent tools apply
    them: a search with an area the person named saves it (set_plan_area is no longer an agent tool)."""
    from app.persistence import plan_edits
    return _guarded(lambda: plan_edits.set_area(plan["id"], user, area))


def test_a_stale_editor_is_refused_and_a_fresh_one_succeeds(client, plan):
    seen = version(client, plan)                                          # the web editor opens at this version
    assert set_area(plan, "downtown", BESTE)["done"] is True                 # meanwhile, the chat changes the plan
    stale = patch(client, plan, ANU, {"title": "Friday dinner"}, expected=seen)
    assert stale.status_code == 409 and f"version {seen + 1}" in stale.json()["detail"]
    assert client.get(f"/api/plans/{plan['id']}", params={"user_id": ANU}).json()["version"] == seen + 1

    ok = patch(client, plan, ANU, {"title": "Friday dinner"}, expected=seen + 1)                  # reloaded, then edits
    assert ok.status_code == 200 and ok.json() == {"version": seen + 2, "changed": ["title"]}
    assert patch(client, plan, ANU, {"title": "Friday dinner"}, expected=seen + 2).json()["changed"] == []   # no-op: nothing changes
    assert version(client, plan) == seen + 2                                                      # ...and no new version


def test_two_simultaneous_edits_cannot_both_win(client, plan):
    from main import app
    base = version(client, plan)
    results, gate = [], threading.Barrier(2)

    def edit(title):
        c = TestClient(app)
        gate.wait()
        results.append(c.patch(f"/api/plans/{plan['id']}", params={"user_id": ANU}, json={"changes": {"title": title}, "expected_version": base}).status_code)

    threads = [threading.Thread(target=edit, args=(t,)) for t in ("Plan A", "Plan B")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [200, 409]                                  # exactly one edit applied
    assert version(client, plan) == base + 1


def test_what_may_be_edited_and_by_whom(client, plan):
    v = version(client, plan)
    assert patch(client, plan, BESTE, {"title": "Mine now"}).status_code == 403                    # organizer only
    for bad in ({"colour": "red"}, {"party_size": 0}, {"party_size": 21}, {"party_size": "4"}, {"budget_tier": 0}, {"budget_tier": 5},
                {"intent": "party"}, {"category": "surprise"}, {"vibes": ["a"] * 6}, {"title": "x" * 101}, {}):
        assert patch(client, plan, ANU, bad).status_code == 422, bad
    assert patch(client, plan, ANU, {"party_size": 4, "budget_tier": 2, "vibes": ["Quiet", " lively "], "intent": "dining"}).status_code == 200
    view = client.get(f"/api/plans/{plan['id']}", params={"user_id": ANU}).json()
    assert view["party_size"] == 4 and view["version"] == v + 1                                    # one edit, one version
    assert patch(client, plan, ANU, {"title": None}).status_code == 200                            # clearing a field is fine


def test_the_chat_tools_use_the_same_rules(client, plan):
    ask = update_plan_details.func(title="Birthday", config=CFG(ANU))
    assert ask["needs_confirmation"] is True and ask["changes"] == {"title": "Birthday"}
    assert update_plan_details.func(title="Birthday", confirmed=True, config=CFG(BESTE))["done"] is False       # not the organizer
    assert update_plan_details.func(title="Birthday", confirmed=True, config=CFG(ANU))["changed"] == ["title"]
    assert update_plan_details.func(budget_tier=9, confirmed=True, config=CFG(ANU))["done"] is False
    assert set_area(plan, "  ", BESTE)["done"] is False
    assert set_area(plan, "downtown", DIEGO)["done"] is False                              # not in the plan
    v = version(client, plan)
    assert set_area(plan, "downtown", MINHAE)["changed"] == []                              # same area: no change
    assert version(client, plan) == v


def test_what_bumps_the_version_and_what_does_not(client, plan):
    v = version(client, plan)
    client.post(f"/api/plans/{plan['id']}/rsvp", params={"user_id": BESTE}, json={"status": "accepted"})
    cast_vote(plan["id"], ANU, plan["option"])
    assert version(client, plan) == v                                                              # personal answers never conflict

    rank_venues.func(venues=[{"place_id": "v-2", "name": "Beta", "address": "2 B St"}], config=CFG(ANU))
    assert version(client, plan) == v + 1                                                          # the option list changed
    from app.persistence.plans import record_participants
    record_participants(TEAM, ANU, None, [ANU, BESTE])                                             # the roster changed (others removed)
    assert version(client, plan) == v + 2


def test_every_organizer_edit_honours_the_version(client, plan):
    stale = version(client, plan) - 1
    when = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    assert client.post(f"/api/plans/{plan['id']}/reschedule", params={"user_id": ANU}, json={"start_at": when, "expected_version": stale}).status_code == 409
    assert client.post(f"/api/plans/{plan['id']}/organizer", params={"user_id": ANU}, json={"new_organizer_id": BESTE, "expected_version": stale}).status_code == 409
    assert client.post(f"/api/plans/{plan['id']}/cancel-plan", params={"user_id": ANU}, json={"expected_version": stale}).status_code == 409
    assert client.post(f"/api/plans/{plan['id']}/reschedule", params={"user_id": ANU}, json={"start_at": when, "expected_version": stale + 1}).status_code == 200


def test_a_booked_plan_can_no_longer_be_edited(client, plan):
    with session_scope() as s:
        s.get(Plan, uuid.UUID(plan["id"])).status = "booked"
    assert patch(client, plan, ANU, {"title": "Too late"}).status_code == 409
    assert set_area(plan, "elsewhere", BESTE)["done"] is False
