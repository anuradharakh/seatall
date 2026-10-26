"""People described in chat live on the plan in Postgres; recent contacts come from plan history.

Run with local Postgres up:  make test-db
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import resolve_participants
from app.db.models import Guest, Plan, PlanParticipant
from app.db.session import session_scope
from app.memory import chat_guests
from app.persistence import contacts
from app.services import user_db
from scripts.seed import sid

ANU, BESTE, MINHAE = (str(sid("user", h)) for h in ("anu", "beste", "minhae"))
CHAT = "guest-chat-1"


def cfg(chat=CHAT, user=ANU):
    return {"configurable": {"user_id": user, "thread_id": chat}}


def test_what_you_say_about_someone_off_seatall_is_kept_on_the_plan_and_accumulates(seeded):
    out = resolve_participants.func(config=cfg(), people_text="me and Lena", food_outing=True,   # a meal (4b)
                                    guest_preferences=[{"name": "Lena", "dietary": ["vegan"], "cuisines": ["Thai"]}])
    user_db.store_guest_prefs(CHAT, [{"name": "lena", "avoid": ["Seafood"], "budget_per_person": 30}], ANU)    # later, same person
    (rec,) = chat_guests.records(CHAT)
    assert rec == {"name": "lena", "cuisines": ["Thai"], "dietary": ["vegan"], "avoid": ["Seafood"], "budget_per_person": 30}
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == CHAT))
        parts = s.execute(select(Guest.display_name, PlanParticipant.plan_prefs_source).join(
            PlanParticipant, PlanParticipant.guest_id == Guest.id).where(PlanParticipant.plan_id == plan.id)).all()
    assert parts == [("lena", "stated_by_friend")]                                    # one guest, not two; never a user profile
    assert {"name": "Lena", "kind": "guest"} in [{k: m[k] for k in ("name", "kind")} for m in out["members"]]   # folded into the plan profile
    assert "Thai" in out["cuisines_ranked"] and "vegan" in out["dietary_must_accommodate"]


def test_it_survives_the_process_and_is_scoped_to_one_chat(seeded):
    assert [r["name"] for r in chat_guests.records(CHAT)] == ["lena"]                  # read straight back from Postgres
    assert chat_guests.records(CHAT, ["LENA"])[0]["dietary"] == ["vegan"]              # names match case-insensitively
    assert chat_guests.records(CHAT, ["Someone"]) == []
    assert chat_guests.records("another-chat") == []                                  # another chat never sees her


def test_real_seatall_users_are_never_stored_as_guests(seeded):
    user_db.store_guest_prefs(CHAT, [{"name": "Beste", "dietary": ["vegan"]}], ANU)
    assert [r["name"] for r in chat_guests.records(CHAT)] == ["lena"]


def test_guests_appear_in_the_plan_view_by_name(seeded):
    from main import app
    with session_scope() as s:
        pid = str(s.scalar(select(Plan.id).where(Plan.thread_id == CHAT)))
    view = TestClient(app).get(f"/api/plans/{pid}", params={"user_id": ANU}).json()
    guests = [p for p in view["participants"] if p["is_guest"]]
    assert [(g["name"], g["user_id"]) for g in guests] == [("lena", None)]


def test_recent_contacts_come_from_plans_newest_first_without_you_or_guests(seeded):
    resolve_participants.func(config=cfg("c-old", ANU), people_text="", member_ids=[BESTE])
    resolve_participants.func(config=cfg("c-new", ANU), people_text="", member_ids=[MINHAE])
    got = contacts.recent(ANU)
    assert [c["name"] for c in got][:2] == ["Minhae", "Beste"]                         # most recent plan first
    assert ANU not in [c["user_id"] for c in got] and "lena" not in str(got)
    assert contacts.recent(ANU, limit=1) == [got[0]]
    assert contacts.recent("not-a-user") == []

    from main import app
    assert TestClient(app).get(f"/users/{ANU}/recent-contacts").json()[0]["name"] == "Minhae"
