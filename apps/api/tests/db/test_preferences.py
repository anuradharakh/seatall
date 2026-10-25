"""S9a gate: chat-stated preferences land where the rules say (no LLM needed).

Run with local Postgres up:  make test-db
"""

import pytest
from sqlalchemy import select

from app.agents.tools import remember_preference, resolve_participants
from app.data import directory
from app.db.models import MemorySuggestion, Plan, PlanParticipant, UserPreferences
from app.db.session import session_scope
from scripts.seed import sid

ALBERTO, BESTE = str(sid("user", "alberto")), str(sid("user", "beste"))
CHAT = str(sid("group-chat", "dinner_duo"))


def say(kind, field, values, about=None, speaker=ALBERTO, chat=CHAT, quote=""):
    cfg = {"configurable": {"user_id": speaker, "thread_id": chat}}
    return remember_preference.func(kind=kind, field=field, values=values, about=about, quote=quote, config=cfg)


def profile(user):
    with session_scope() as s:
        p = s.get(UserPreferences, __import__("uuid").UUID(user))
        return {"likes": p.cuisines_like, "dislikes": p.cuisines_dislike, "dietary": p.dietary, "meta": p.field_meta, "declined": p.declined_fields}


def plan_prefs(user):
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == CHAT))
        part = s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == __import__("uuid").UUID(user)))
        return part.plan_prefs, part.plan_prefs_source


def test_a_permanent_dislike_moves_to_dislikes_and_is_marked_as_chat(seeded):
    assert "Italian" in profile(ALBERTO)["likes"]
    out = say("permanent", "cuisines_dislike", ["italian"], quote="I hate Italian")
    assert (out["saved"], out["where"]) == (True, "profile")
    p = profile(ALBERTO)
    assert "Italian" in p["dislikes"] and "Italian" not in p["likes"]            # removed from likes
    assert p["meta"]["cuisines_dislike"]["source"] == "chat"
    assert "Italian" in directory.USERS[ALBERTO]["preferences"]["cuisines_dislike"]   # the agent sees it right away


def test_a_dietary_statement_is_validated_and_a_declined_field_is_reopened(seeded):
    bad = say("permanent", "dietary", ["keto"])
    assert bad["saved"] is False and "dietary must be from" in bad["message"]
    with session_scope() as s:
        s.get(UserPreferences, __import__("uuid").UUID(BESTE)).declined_fields = ["dietary"]
    assert say("permanent", "dietary", ["Gluten-Free"], speaker=BESTE)["saved"] is True
    p = profile(BESTE)
    assert "gluten_free" in p["dietary"] and "dietary" not in p["declined"]       # they chose to share it


def test_a_one_off_statement_stays_in_this_plan_and_shapes_the_plan_profile(seeded):
    before = profile(ALBERTO)["dislikes"]
    assert say("one_off", "cuisines_dislike", ["sushi"])["where"] == "this_plan_only"
    assert profile(ALBERTO)["dislikes"] == before                                  # profile untouched
    assert plan_prefs(ALBERTO) == ({"cuisines_dislike": ["Sushi"]}, "self")
    r = resolve_participants.func(config={"configurable": {"user_id": ALBERTO, "thread_id": CHAT}}, people_text="")
    assert "Sushi" in r["cuisines_avoid"]                                           # this plan avoids it


def test_what_a_friend_says_about_someone_never_touches_their_profile(seeded):
    before = profile(BESTE)
    out = say("permanent", "cuisines_dislike", ["mushrooms"], about="Beste")      # "permanent" is ignored for others
    assert (out["saved"], out["where"]) == (True, "this_plan_only") and "profile is unchanged" in out["message"]
    assert profile(BESTE) == before
    assert plan_prefs(BESTE) == ({"cuisines_dislike": ["Mushrooms"]}, "stated_by_friend")
    r = resolve_participants.func(config={"configurable": {"user_id": ALBERTO, "thread_id": CHAT}}, people_text="")
    assert "Mushrooms" in r["cuisines_avoid"]


def test_a_friends_statement_does_not_override_what_the_person_said_themselves(seeded):
    assert say("one_off", "vibes", ["lively"], speaker=BESTE)["saved"] is True
    out = say("one_off", "vibes", ["quiet"], about="Beste")
    assert out["saved"] is False and out["reason"] == "kept_existing" and "Beste" not in out["message"]   # nothing attributed
    assert plan_prefs(BESTE)[0]["vibes"] == ["lively"]


def test_unclear_statements_become_suggestions_not_profile_changes(seeded):
    before = profile(ALBERTO)
    out = say("unclear", "dietary", ["vegan"], quote="I'm trying to eat less meat")
    assert (out["saved"], out["where"]) == (True, "suggestion")
    assert profile(ALBERTO) == before
    with session_scope() as s:
        sug = s.scalar(select(MemorySuggestion).where(MemorySuggestion.user_id == __import__("uuid").UUID(ALBERTO)))
    assert (sug.field, sug.value, sug.quote, sug.status) == ("dietary", "vegan", "I'm trying to eat less meat", "pending")


def test_unknown_people_and_bad_input_are_reported_not_raised(seeded):
    assert say("one_off", "vibes", ["quiet"], about="Nobody")["reason"] == "not_in_plan"
    assert say("sometimes", "vibes", ["quiet"])["saved"] is False
    assert say("permanent", "budget_tier", ["9"])["saved"] is False
    assert say("permanent", "budget_tier", ["$$$"])["saved"] is True
    assert say("permanent", "cuisines_like", [])["saved"] is False
    assert say("permanent", "vibes", ["quiet"], speaker="user_001")["saved"] is False
