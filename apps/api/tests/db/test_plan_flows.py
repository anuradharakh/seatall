"""S15b gate: suggest a change, reschedule, hand off, cancel the plan (no LLM needed).

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import (cancel_plan, hand_off_plan, rank_venues, set_plan_time, resolve_participants,
                              suggest_change)
from app.db.models import Booking, Message, Notification, Plan, PlanOption, PlanParticipant, PlanSuggestion
from app.db.session import session_scope
from scripts.seed import sid
from tests.db.confirm import confirm_flow

ANU, BESTE, MINHAE, ALBERTO, DIEGO = (str(sid("user", h)) for h in ("anu", "beste", "minhae", "alberto", "diego"))
TEAM = str(sid("group-chat", "seatall_team"))             # Anu (admin) + Beste, Minhae, Alberto
VENUES = [{"place_id": "f-a", "name": "Alpha", "address": "1 A St"}, {"place_id": "f-b", "name": "Beta", "address": "2 B St"}]


def later(days=3, hour=13):
    return (datetime.now(timezone.utc) + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def plan(seeded, client):
    cfg = {"configurable": {"user_id": ANU, "thread_id": TEAM}}
    resolve_participants.func(config=cfg, people_text="")
    options = {v["name"]: v["option_id"] for v in rank_venues.func(venues=VENUES, config=cfg)["ranked_venues"]}
    with session_scope() as s:
        p = s.scalar(select(Plan).where(Plan.thread_id == TEAM))
        pid = str(p.id)
    for u in (BESTE, MINHAE, ALBERTO):
        client.post(f"/api/plans/{pid}/rsvp", params={"user_id": u}, json={"status": "accepted"})
    return {"id": pid, "alpha": options["Alpha"], "beta": options["Beta"]}


def post(client, plan, path, user, **body):
    return client.post(f"/api/plans/{plan['id']}/{path}", params={"user_id": user}, json=body)


def statuses(plan):
    with session_scope() as s:
        rows = s.execute(select(PlanParticipant.user_id, PlanParticipant.response_status).where(
            PlanParticipant.plan_id == uuid.UUID(plan["id"]))).all()
        return {str(u): st for u, st in rows}


def current(plan):
    with session_scope() as s:
        p = s.get(Plan, uuid.UUID(plan["id"]))
        return {"status": p.status, "version": p.version, "revision": p.revision, "start_at": p.start_at, "organizer": str(p.organizer_id),
                "selected": str(p.selected_option_id) if p.selected_option_id else None}


def alerts(plan, kind):
    with session_scope() as s:
        return sorted(str(n.user_id) for n in s.scalars(select(Notification).where(
            Notification.plan_id == uuid.UUID(plan["id"]), Notification.type == kind)))


# ── suggest a change ─────────────────────────────────────────────────────────
def test_a_suggestion_is_not_a_decline_and_only_the_organizer_hears_about_it(client, plan):
    r = post(client, plan, "suggestions", BESTE, kind="time", proposed_start_at=later(4, 10).isoformat(), note="mornings are easier")
    assert r.status_code == 200 and r.json()["status"] == "open" and r.json()["by"] == "Beste"
    assert statuses(plan)[BESTE] == "accepted"                                       # still in
    assert alerts(plan, "suggestion_made") == [ANU]                                  # only the organizer
    with session_scope() as s:
        assert any("Beste suggests moving it to" in m.text for m in s.scalars(select(Message).where(
            Message.plan_id == uuid.UUID(plan["id"]), Message.sender_type == "system")))
    listed = client.get(f"/api/plans/{plan['id']}/suggestions", params={"user_id": MINHAE}).json()["suggestions"]
    assert [x["by"] for x in listed] == ["Beste"]


def test_suggestion_rules(client, plan):
    assert post(client, plan, "suggestions", BESTE, kind="time").status_code == 422                        # no time given
    assert post(client, plan, "suggestions", BESTE, kind="venue", proposed_option_id=str(uuid.uuid4())).status_code == 422
    assert post(client, plan, "suggestions", BESTE, kind="other").status_code == 422                       # nothing said
    assert post(client, plan, "suggestions", BESTE, kind="whenever", note="x").status_code == 422
    assert post(client, plan, "suggestions", DIEGO, kind="other", note="hi").status_code == 403            # not in the plan
    assert client.get(f"/api/plans/{plan['id']}/suggestions", params={"user_id": DIEGO}).status_code == 403


def test_accepting_a_time_suggestion_reschedules_and_asks_everyone_again(client, plan):
    sug = client.get(f"/api/plans/{plan['id']}/suggestions", params={"user_id": ANU}).json()["suggestions"][0]
    assert post(client, plan, f"suggestions/{sug['id']}/accept", BESTE).status_code == 403                 # only the organizer decides
    before = current(plan)
    out = post(client, plan, f"suggestions/{sug['id']}/accept", ANU)
    assert out.status_code == 200 and out.json()["status"] == "accepted"
    after = current(plan)
    assert after["start_at"] is not None and after["revision"] == before["revision"] + 1 and after["version"] > before["version"]
    st = statuses(plan)
    assert st[ANU] == "accepted" and {st[BESTE], st[MINHAE], st[ALBERTO]} == {"pending"}                   # RSVPs reset
    assert sorted(alerts(plan, "plan_updated")) == sorted([BESTE, MINHAE, ALBERTO])
    assert post(client, plan, f"suggestions/{sug['id']}/accept", ANU).status_code == 409                   # decided once


def test_a_venue_suggestion_selects_that_option_and_a_dismissal_changes_nothing(client, plan):
    for u in (BESTE, MINHAE, ALBERTO):
        client.post(f"/api/plans/{plan['id']}/rsvp", params={"user_id": u}, json={"status": "accepted"})
    v = post(client, plan, "suggestions", MINHAE, kind="venue", proposed_option_id=plan["beta"]).json()
    assert post(client, plan, f"suggestions/{v['id']}/accept", ANU).json()["plan_status"] == "ready_to_book"
    assert current(plan)["selected"] == plan["beta"]

    o = post(client, plan, "suggestions", ALBERTO, kind="other", note="bring a birthday cake").json()
    before = current(plan)
    assert post(client, plan, f"suggestions/{o['id']}/dismiss", ANU).json()["status"] == "dismissed"
    assert current(plan)["selected"] == before["selected"] and current(plan)["start_at"] == before["start_at"]


# ── reschedule / hand off / cancel ───────────────────────────────────────────
def test_only_the_organizer_reschedules_and_the_time_must_be_ahead(client, plan):
    when = later(6).isoformat()
    assert post(client, plan, "reschedule", BESTE, start_at=when).status_code == 403
    assert post(client, plan, "reschedule", ANU, start_at="2020-01-01T10:00:00+00:00").status_code == 422
    assert post(client, plan, "reschedule", ANU, start_at=when, end_at="2020-01-01T10:00:00+00:00").status_code == 422
    assert post(client, plan, "reschedule", ANU, start_at="soon").status_code == 422
    before = current(plan)
    assert post(client, plan, "reschedule", ANU, start_at=when).status_code == 200
    assert current(plan)["revision"] == before["revision"] + 1


def test_handing_the_plan_over_needs_an_accepted_participant(client, plan):
    for u in (BESTE, MINHAE, ALBERTO):
        client.post(f"/api/plans/{plan['id']}/rsvp", params={"user_id": u}, json={"status": "accepted"})
    client.post(f"/api/plans/{plan['id']}/rsvp", params={"user_id": ALBERTO}, json={"status": "pending"})
    assert post(client, plan, "organizer", BESTE, new_organizer_id=MINHAE).status_code == 403              # not the organizer
    assert post(client, plan, "organizer", ANU, new_organizer_id=ALBERTO).status_code == 422               # hasn't accepted
    assert post(client, plan, "organizer", ANU, new_organizer_id=DIEGO).status_code == 422                  # not in the plan
    assert post(client, plan, "organizer", ANU, new_organizer_id=ANU).status_code == 422
    assert post(client, plan, "organizer", ANU, new_organizer_id=MINHAE).status_code == 200
    assert current(plan)["organizer"] == MINHAE
    with session_scope() as s:
        flags = dict(s.execute(select(PlanParticipant.user_id, PlanParticipant.is_organizer).where(PlanParticipant.plan_id == uuid.UUID(plan["id"]))).all())
    assert [str(u) for u, f in flags.items() if f] == [MINHAE]                                              # exactly one organizer
    assert post(client, plan, "reschedule", ANU, start_at=later(7).isoformat()).status_code == 403          # Anu lost the powers
    assert post(client, plan, "reschedule", MINHAE, start_at=later(7).isoformat()).status_code == 200
    assert client.get(f"/api/plans/{plan['id']}", params={"user_id": MINHAE}).json()["book_option_ids"] is not None
    assert alerts(plan, "plan_updated").count(ANU) >= 1


def test_cancelling_a_plan_tells_everyone_and_a_booked_plan_needs_the_booking_cancelled(client, plan, monkeypatch):
    from app.services import booking_flow
    with session_scope() as s:
        option = s.get(PlanOption, uuid.UUID(plan["alpha"]))
        s.add(Booking(plan_id=uuid.UUID(plan["id"]), option_id=option.id, booked_by=uuid.UUID(MINHAE), provider="mock", status="confirmed",
                      start_at=later(), party_size=4, booking_phone_e164="+13125550101", idempotency_key=str(uuid.uuid4())))
        s.get(Plan, uuid.UUID(plan["id"])).status = "booked"
    assert post(client, plan, "cancel-plan", ANU).status_code == 403
    assert post(client, plan, "cancel-plan", MINHAE).status_code == 409                                      # has a booking: say so explicitly

    calls = []
    def fake_cancel(plan_id, user_id, confirmed):           # as the real one: the booking ends, the plan is planning again
        calls.append(confirmed)
        with session_scope() as s:
            s.get(Plan, uuid.UUID(plan_id)).status = "planning"
            for b in s.scalars(select(Booking).where(Booking.plan_id == uuid.UUID(plan_id))):
                b.status = "cancelled"
        return {"cancelled": True, "fee_cents": 0}
    monkeypatch.setattr(booking_flow, "cancel_booking", fake_cancel)
    out = post(client, plan, "cancel-plan", MINHAE, with_booking=True)
    assert out.status_code == 200 and out.json()["booking_cancelled"] is True and calls == [True]
    with session_scope() as s:                                       # cancel_plan itself ends the plan and tells everyone
        assert s.get(Plan, uuid.UUID(plan["id"])).status == "cancelled"
    assert post(client, plan, "cancel-plan", MINHAE).status_code == 409                                      # already cancelled


def test_cancelling_a_plan_without_a_booking_alerts_everyone_else(client, seeded):
    chat = str(sid("group-chat", "dinner_duo"))
    cfg = {"configurable": {"user_id": ALBERTO, "thread_id": chat}}
    resolve_participants.func(config=cfg, people_text="")
    with session_scope() as s:
        pid = str(s.scalar(select(Plan.id).where(Plan.thread_id == chat)))
    out = client.post(f"/api/plans/{pid}/cancel-plan", params={"user_id": ALBERTO}, json={})
    assert out.status_code == 200 and out.json() == {"status": "cancelled", "booking_cancelled": False}
    with session_scope() as s:
        assert [str(n.user_id) for n in s.scalars(select(Notification).where(Notification.plan_id == uuid.UUID(pid), Notification.type == "plan_cancelled"))] != []
        assert s.get(Plan, uuid.UUID(pid)).cancelled_at is not None


# ── the chat tools ───────────────────────────────────────────────────────────
def test_the_chat_tools_follow_the_same_rules(seeded):
    chat = str(sid("group-chat", "veg_friends"))                    # Alberto (admin) + others
    cfg = lambda u, said="can we do 1pm": {"configurable": {"user_id": u, "thread_id": chat, "run": {"user_message": said}}}
    resolve_participants.func(config=cfg(ALBERTO), people_text="")
    with session_scope() as s:
        pid = s.scalar(select(Plan.id).where(Plan.thread_id == chat))
        others = [str(u) for u in s.scalars(select(PlanParticipant.user_id).where(PlanParticipant.plan_id == pid, PlanParticipant.is_organizer.is_(False)))]
    day = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d")

    mine = suggest_change.func(kind="time", date=day, time_of_day="11am", note="brunch?", config=cfg(others[0]))
    assert mine["done"] is True and mine["status"] == "open"
    assert suggest_change.func(kind="time", config=cfg(others[0]))["done"] is False                          # needs a date and time

    first = set_plan_time.func(date=day, time_of_day="7pm", config=cfg(ALBERTO, "dinner at 7pm"))
    assert first["done"] is True and "needs_confirmation" not in first                  # a first time: saved at once
    asked = set_plan_time.func(date=day, time_of_day="1pm", config=cfg(ALBERTO))
    assert asked["done"] is False and asked["needs_confirmation"] is True                 # moving it: their yes first
    assert set_plan_time.func(date=day, time_of_day="1pm", config=cfg(others[0]))["suggested"] is True   # not the organizer
    moved = confirm_flow(set_plan_time, cfg(ALBERTO), date=day, time_of_day="1pm")
    assert moved["done"] is True and moved["revision"] == 2

    assert cancel_plan.func(config=cfg(ALBERTO))["needs_confirmation"] is True
    assert confirm_flow(cancel_plan, cfg(ALBERTO))["done"] is True
    assert hand_off_plan.func(to_name="Nobody", config=cfg(ALBERTO))["done"] is False


def test_the_organizer_can_decide_a_suggestion_from_the_chat(seeded):
    from app.agents.tools import decide_suggestion
    chat = str(sid("group-chat", "college_friends"))
    cfg = lambda u: {"configurable": {"user_id": u, "thread_id": chat}}
    jordan = str(sid("user", "jordan"))
    resolve_participants.func(config=cfg(jordan), people_text="")
    with session_scope() as s:
        pid = s.scalar(select(Plan.id).where(Plan.thread_id == chat))
        member = str(s.scalar(select(PlanParticipant.user_id).where(PlanParticipant.plan_id == pid, PlanParticipant.is_organizer.is_(False))))
    day = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d")
    assert decide_suggestion.func(accept=True, config=cfg(jordan))["message"] == "There is no open suggestion."
    suggest_change.func(kind="time", date=day, time_of_day="2pm", config=cfg(member))

    # accepting a time moves the plan: a summary first, then the organizer's own yes (checked by the server; it was a
    # model-set `confirmed` flag); a non-organizer is refused before anything is proposed
    assert decide_suggestion.func(accept=True, config=cfg(member))["done"] is False                          # not the organizer
    ask = decide_suggestion.func(accept=True, config=cfg(jordan))
    assert ask["needs_confirmation"] is True and "suggestion" in ask["confirmation"]["summary"]
    done = confirm_flow(decide_suggestion, cfg(jordan), accept=True)
    assert done["done"] is True and done["status"] == "accepted"
    with session_scope() as s:
        assert s.get(Plan, pid).revision == 2


def test_accepting_a_suggestion_with_your_own_time_moves_the_plan_once_to_your_time(seeded):
    # test_001 trace: "let's move it to Sunday at 6:30pm" accepted Beste's suggestion and the summary showed HER time
    # (7 PM); the organizer's 6:30 was lost
    from zoneinfo import ZoneInfo
    from app.agents.tools import decide_suggestion
    chat = str(sid("group-chat", "college_friends"))
    jordan = str(sid("user", "jordan"))
    cfg = lambda u, said="x": {"configurable": {"user_id": u, "thread_id": chat, "run": {"user_message": said}}}
    resolve_participants.func(config=cfg(jordan), people_text="")
    with session_scope() as s:
        pid = s.scalar(select(Plan.id).where(Plan.thread_id == chat, Plan.status != "cancelled").order_by(Plan.created_at.desc()))
        member = str(s.scalar(select(PlanParticipant.user_id).where(PlanParticipant.plan_id == pid, PlanParticipant.is_organizer.is_(False))))
    day = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d")
    suggest_change.func(kind="time", date=day, time_of_day="2pm", config=cfg(member, "can we do 2pm?"))
    ask = decide_suggestion.func(accept=True, config=cfg(jordan, "ok, but at 4:30pm"))
    assert "4:30 PM" in ask["confirmation"]["summary"]
    done = confirm_flow(decide_suggestion, cfg(jordan, "ok, but at 4:30pm"), accept=True)
    assert done["done"] is True and done["status"] == "accepted"
    with session_scope() as s:
        plan = s.get(Plan, pid)
        assert plan.start_at.astimezone(ZoneInfo("America/Chicago")).strftime("%H:%M") == "16:30"
