"""S24b gate: Jev answers What / Where / Occasion, the answers stick per plan through the decision log, and the modes
behave (a fake Jev; no network, no LLM).

Run with local Postgres up:  make test-db
"""

import time
import uuid

import pytest

from app.agents import decisions, routing
from scripts.seed import sid

PLAN_LESS = None
DUO_CHAT = str(sid("group-chat", "dinner_duo"))       # 2 people
TEAM_CHAT = str(sid("group-chat", "seatall_team"))    # 4 people


class FakeJev:
    """Picks answers from words in the message; remembers what it was asked."""

    WHAT = {"brunch": "restaurant_meal", "bowling": "activity_venue", "karaoke": "karaoke", "potluck":
            "everyone_brings_cooks_potluck_bbq_cook_together", "date night": "restaurant_meal",
            "something friday": "unclear", "haha": "not_planning", "then dinner": "mixed"}
    WHERE = {"at mine": "home", "downtown": "out"}
    OCCASION = {"birthday": "birthday", "date night": "date_night"}

    def __init__(self):
        self.asked = []

    @staticmethod
    def _pick(words, message, default):
        return next((v for k, v in words.items() if k in message.lower()), default)

    def choices(self, state, questions):
        self.asked.append((state, questions))
        m = state["message"]
        return {"what": {self._pick(self.WHAT, m, "unclear"): 0.9, "tour": 0.05},
                "where": {self._pick(self.WHERE, m, "not_said"): 0.9},
                "occasion": {self._pick(self.OCCASION, m, "none"): 0.9}}, "jev-test"


@pytest.fixture
def jev(seeded, monkeypatch):
    fake = FakeJev()
    monkeypatch.setattr(routing, "_jev", lambda: fake)
    return fake


def _routes(chat):
    return [(d["output"]["label"], d["route"]) for d in decisions.decisions(conversation_id=chat, point="routing")]


def test_jev_answers_three_questions_and_the_decision_is_logged(jev):
    f = routing.route("chat_r1", PLAN_LESS, "u1", "brunch sunday?")
    assert (f.status, f.current.name) == ("clear", "Restaurant Meal")
    state, questions = jev.asked[0]
    assert set(questions) == {"what", "where", "occasion"} and len(questions["what"][1]) == 32 + 5 + 3
    assert state["message"] == "brunch sunday?" and state["plan_so_far"] is None
    (row,) = decisions.decisions(conversation_id="chat_r1", point="routing")
    out = row["output"]
    assert row["route"] == "clear" and out["category"] == "Food & Drinks" and out["sections"] == ["food_drinks"]
    assert (out["where"], out["jev_where"], out["occasion"], out["jev_occasion"]) == ("out", "not_said", None, "none")
    assert row["confidence"] == 0.9 and row["model"] == "jev-test"


def test_the_answers_stick_and_a_change_is_flagged_once_then_flip_flopping(jev):
    chat = "chat_r2"
    routing.route(chat, PLAN_LESS, "u1", "karaoke at mine for my birthday")
    kept = routing.route(chat, PLAN_LESS, "u1", "haha yes")                     # chatter keeps all three
    assert kept.status == "kept" and kept.current.name == "Karaoke"
    assert kept.where == "home" and kept.occasion.name == "Birthday"
    assert jev.asked[-1][0]["plan_so_far"] == "Karaoke"                          # Jev sees the plan so far
    assert routing.route(chat, PLAN_LESS, "u1", "actually bowling downtown").status == "changed"
    again = routing.route(chat, PLAN_LESS, "u1", "bowling it is")
    assert again.status == "clear" and again.where == "out" and again.occasion.name == "Birthday"
    assert routing.route(chat, PLAN_LESS, "u1", "no, karaoke").status == "flip_flop"


def _plan(thread):
    from sqlalchemy import select
    from app.db.models import Plan
    from app.db.session import session_scope
    from app.persistence.plans import record_participants
    alberto, beste = str(sid("user", "alberto")), str(sid("user", "beste"))
    record_participants(thread, alberto, None, [alberto, beste])
    with session_scope() as s:
        return str(s.scalar(select(Plan.id).where(Plan.thread_id == thread)))


def test_the_label_from_before_the_plan_existed_carries_into_the_plan(jev):
    # live case: "@SeatAll help us plan" was labelled Games before SeatAll created the plan; the next message,
    # once the plan existed, looked only at the plan's labels and saw nothing before it
    chat = "chat_carry"
    routing.route(chat, PLAN_LESS, "u1", "karaoke at mine for my birthday")     # no plan yet
    plan = _plan("carry-1")                                                      # SeatAll makes the plan
    kept = routing.route(chat, plan, "u1", "haha yes")
    assert kept.status == "kept" and kept.current.name == "Karaoke"
    assert kept.where == "home" and kept.occasion.name == "Birthday"


def test_an_older_plans_labels_never_leak_into_a_new_plan(jev):
    chat = "chat_two_plans"
    routing.route(chat, PLAN_LESS, "u1", "bowling friday?")
    first = _plan("two-plans-1")
    routing.route(chat, first, "u1", "bowling it is")                          # last week's plan: bowling
    routing.route(chat, PLAN_LESS, "u1", "brunch sunday?")                      # this week, before the new plan
    second = _plan("two-plans-2")
    kept = routing.route(chat, second, "u1", "haha yes")
    assert kept.status == "kept" and kept.current.name == "Restaurant Meal"     # brunch, not bowling


def test_unclear_is_flagged_so_the_agent_asks_only_once(jev):
    chat = "chat_r3"
    first = routing.route(chat, PLAN_LESS, "u1", "let's do something friday")
    assert first.status == "unclear" and first.asked_before is False
    second = routing.route(chat, PLAN_LESS, "u1", "let's do something friday maybe")
    assert second.asked_before is True and "don't ask again" in routing.plan_line(second)


def test_date_night_counts_only_for_two_people(jev):
    alberto = str(sid("user", "alberto"))
    duo = routing.route(DUO_CHAT, PLAN_LESS, alberto, "date night saturday?")
    assert duo.occasion is not None and duo.occasion.name == "Date Night"
    beste = str(sid("user", "beste"))
    team = routing.route(TEAM_CHAT, PLAN_LESS, beste, "date night with the girls!")
    assert team.occasion is None and team.occasion_dropped == "date_night"


def test_live_mode_gives_the_prompt_lines_and_sections(jev, monkeypatch):
    monkeypatch.setenv("SEATALL_ROUTING", "on")
    out = routing.for_run("chat_r4", PLAN_LESS, "u1", "potluck at mine saturday")
    assert out["sections"] == ["hangouts"]
    assert out["line"].startswith("Outing: Everyone Brings / Cooks (Potluck / BBQ / Cook Together) (At Home, 0.90).")
    assert "Where: at someone's home" in out["line"]
    assert out["restaurants"] == "none"                                       # S24b2: no restaurant flow at home
    (row,) = decisions.decisions(conversation_id="chat_r4", point="routing")
    assert row["output"]["restaurants"] == "none"


def test_a_plan_that_already_has_venues_keeps_the_restaurant_flow(jev, monkeypatch):
    from app.agents.tools import rank_venues
    monkeypatch.setenv("SEATALL_ROUTING", "on")
    plan = _plan("venues-1")
    venues = [{"place_id": f"rv-{i}", "name": n, "address": f"{i} Main St", "rating": 4.5} for i, n in enumerate(["Alpha", "Beta"], 1)]
    rank_venues.func(venues=venues, config={"configurable": {"user_id": str(sid("user", "alberto")), "thread_id": "venues-1"}})
    out = routing.for_run("chat_r9", plan, "u1", "potluck at mine saturday")
    assert out["sections"] == ["hangouts"] and out["restaurants"] == "full"


def test_shadow_mode_labels_in_the_background_and_gives_the_prompt_nothing(jev, monkeypatch):
    monkeypatch.setenv("SEATALL_ROUTING", "shadow")
    assert routing.for_run("chat_r5", PLAN_LESS, "u1", "karaoke tonight") is None   # the prompt doesn't change
    for _ in range(50):
        if _routes("chat_r5"):
            break
        time.sleep(0.05)
    assert _routes("chat_r5") == [("karaoke", "clear")]                       # ... but the label was logged


def test_off_does_nothing_and_no_jev_means_unknown(seeded, monkeypatch):
    monkeypatch.setenv("SEATALL_ROUTING", "off")
    assert routing.for_run("chat_r6", PLAN_LESS, "u1", "brunch?") is None and _routes("chat_r6") == []
    monkeypatch.setattr(routing, "_jev", lambda: None)                        # no key / Jev down
    f = routing.route("chat_r7", PLAN_LESS, "u1", "brunch?")
    assert f.status == "unknown" and routing.plan_line(f) == "" and _routes("chat_r7") == [("unknown", "unknown")]


def test_the_plans_outing_is_saved_and_kept_current(jev):
    """The plan remembers its kind of outing (plans.subcategory = the sheet's activity id): set when routing is sure,
    changed when the group changes its mind, untouched by small talk; a plan made in a run gets the chat's outing."""
    from sqlalchemy import select
    from app.db.models import Plan
    from app.db.session import session_scope
    from app.persistence.plans import record_participants
    alberto, beste = str(sid("user", "alberto")), str(sid("user", "beste"))
    routing.route("chat_outing", PLAN_LESS, alberto, "brunch sunday?")               # before the plan exists
    record_participants("chat_outing", alberto, None, [alberto, beste])
    with session_scope() as s:
        plan = str(s.scalar(select(Plan.id).where(Plan.thread_id == "chat_outing")))
    def saved():
        with session_scope() as s:
            return s.get(Plan, uuid.UUID(plan)).subcategory
    assert saved() is None
    routing.remember_outing(plan, "chat_outing")                                     # what the runner does after the run
    assert saved() == "restaurant_meal"
    routing.route("chat_outing", plan, beste, "actually let's do bowling instead")
    assert saved() == "activity_venue"                                               # changed
    routing.route("chat_outing", plan, alberto, "haha sounds good")
    assert saved() == "activity_venue"                                               # small talk moves nothing
