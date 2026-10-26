"""Batch 4d / 4e (docs/AGENT_FIX_PLAN.md): one job per tool. A named place or a bowling alley is votable after one
search_places call; rank_venues re-ranks the plan's saved places without a new list; who's coming brings the group's
remembered hints. No LLM.

Run with local Postgres up:  make test-db
"""

from sqlalchemy import select

from app.agents import tools
from app.db.models import Plan, PlanOption
from app.db.session import session_scope
from scripts.seed import sid

BESTE = str(sid("user", "beste"))
LANES = [{"place_id": "lanes-a", "name": "Lucky Lanes", "address": "1 A St", "rating": 4.5, "type": "bowling_alley"},
         {"place_id": "lanes-b", "name": "Pin Palace", "address": "2 B St", "rating": 4.7, "type": "bowling_alley"}]


def cfg(chat):
    return {"configurable": {"user_id": BESTE, "thread_id": chat, "chat_id": chat}}


def options(chat):
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        return [] if plan is None else list(s.scalars(select(PlanOption.name).where(PlanOption.plan_id == plan.id)
                                                      .order_by(PlanOption.rank)))


def test_a_search_saves_what_it_finds_as_options(seeded, monkeypatch):
    monkeypatch.setattr(tools._places, "search_restaurants", lambda query, city, max_results: [dict(v) for v in LANES])
    out = tools.search_places.func(kind="bowling alley", config=cfg("one-job-1"))
    assert out["count"] == 2 and all(v["option_id"] for v in out["venues"])
    assert set(options("one-job-1")) == {"Lucky Lanes", "Pin Palace"}


def test_a_name_lookup_saves_only_the_best_match(seeded, monkeypatch):
    monkeypatch.setattr(tools._places, "search_restaurants", lambda query, city, max_results: [dict(v) for v in LANES])
    out = tools.search_places.func(name="Lucky Lanes", config=cfg("one-job-2"))
    assert [v["name"] for v in out["venues"]] == ["Lucky Lanes"] and options("one-job-2") == ["Lucky Lanes"]


def test_rank_venues_reranks_the_saved_places_without_a_list(seeded, monkeypatch):
    monkeypatch.setattr(tools._places, "search_restaurants", lambda query, city, max_results: [dict(v) for v in LANES])
    tools.search_places.func(kind="bowling alley", config=cfg("one-job-3"))
    out = tools.rank_venues.func(config=cfg("one-job-3"))
    assert out["count"] == 2 and all(v["option_id"] for v in out["ranked_venues"])
    assert len(options("one-job-3")) == 2                                                  # re-ranked, not added again
    assert tools.rank_venues.func(config=cfg("one-job-empty"))["count"] == 0                # nothing saved yet


def test_who_is_coming_brings_the_groups_remembered_hints(seeded, monkeypatch):
    from app.memory import notes
    monkeypatch.setattr(notes, "recall_for_plan", lambda chat, user, query="", plan_id=None:
                        {"memories": [{"text": "Likes quiet places", "about": "the group"}], "count": 1})
    out = tools.resolve_participants.func(people_text="", config=cfg("one-job-4"))
    assert out["remembered"]["memories"][0]["text"] == "Likes quiet places"
    monkeypatch.setattr(notes, "recall_for_plan", lambda chat, user, query="", plan_id=None: {"memories": [], "count": 0})
    assert "remembered" not in tools.resolve_participants.func(people_text="", config=cfg("one-job-5"))


def test_what_they_said_is_kept_when_the_search_is_down(seeded, monkeypatch):
    """6b run: "find us dinner Friday 7pm in West Loop" with Places down lost the day, time and area with the places."""
    def down(query, city, max_results):
        raise RuntimeError("places down")
    monkeypatch.setattr(tools._places, "search_restaurants", down)
    chat = "one-job-down"
    config = {"configurable": {**cfg(chat)["configurable"], "user_timezone": "America/Chicago",
                               "run": {"user_message": "find us dinner friday 7pm in West Loop"}}}
    out = tools.scout_venues.func(area="West Loop", date="friday", time_of_day="7pm", config=config)
    assert out["status"] == "search_unavailable" and out["saved_on_plan"]["area"] == "West Loop" and out["saved_on_plan"]["time"]
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        assert plan.area_preference == "West Loop" and plan.start_at is not None
    assert options(chat) == []                                                           # nothing invented


def test_two_tools_starting_a_plan_at_once_make_one_plan(seeded):
    """test_001 (batch 6b run): resolve_participants and set_plan_time ran in parallel in one model turn, each made a
    plan, and the time went on the one the run didn't continue with."""
    from concurrent.futures import ThreadPoolExecutor
    from app.persistence import plans as plan_store
    chat = "one-job-race"
    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = list(pool.map(lambda _: plan_store.open_plan_id(chat, BESTE), range(6)))
    assert len(set(ids)) == 1
    with session_scope() as s:
        assert len(list(s.scalars(select(Plan).where(Plan.thread_id == chat)))) == 1
