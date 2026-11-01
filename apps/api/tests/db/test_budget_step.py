"""S21k gate: the "Cheaper option" button lowers the plan's budget itself, one step from the budget in effect
(no LLM). Replays the report: the button's text reached the agent, which called nothing, so "cheaper" was lost
and the budget fell back to Beste's $$$ once Anu joined.
Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import rank_venues, resolve_participants
from app.db.models import Plan
from app.db.session import session_scope
from scripts.seed import sid

BESTE, MAYA = str(sid("user", "beste")), str(sid("user", "maya"))      # Beste's profile budget is $$$
VENUES = [{"place_id": "bs-a", "name": "Alpha", "address": "1 A St", "rating": 4.6}]


@pytest.fixture(scope="module")
def client(seeded):
    return TestClient(__import__("main").app)


def _plan(chat):
    rank_venues.func(venues=VENUES, config={"configurable": {"user_id": BESTE, "thread_id": chat}})
    with session_scope() as s:
        return str(s.scalar(select(Plan.id).where(Plan.thread_id == chat)))


def _budget(plan_id):
    with session_scope() as s:
        return s.get(Plan, uuid.UUID(plan_id)).budget_tier


def step(client, plan_id, direction="cheaper", user=BESTE):
    return client.post(f"/api/plans/{plan_id}/budget/{direction}", params={"user_id": user})


def test_cheaper_steps_down_from_the_budget_in_effect_and_stops_at_one(client):
    plan_id = _plan("chat_budget_step_1")
    assert _budget(plan_id) is None                                   # nothing set yet: Beste's profile ($$$) is in effect
    first = step(client, plan_id).json()
    assert (first["was"], first["budget_tier"]) == (3, 2) and _budget(plan_id) == 2
    assert step(client, plan_id).json()["budget_tier"] == 1
    last = step(client, plan_id).json()
    assert (last["was"], last["budget_tier"], last["changed"]) == (1, 1, [])     # already the lowest


def test_the_saved_step_survives_someone_joining(client):
    chat = "chat_budget_step_2"
    plan_id = _plan(chat)
    step(client, plan_id)                                             # $$$ -> $$
    joined = resolve_participants.func(people_text="add Anu", person_names=["Anu"],
                                       config={"configurable": {"user_id": BESTE, "thread_id": chat,
                                                                "run": {"user_message": "add Anu"}}})
    assert joined["budget"] == {**joined["budget"], "tier": 2, "source": "plan"}   # not back to $$$


def test_pricier_caps_at_four_and_outsiders_or_bad_directions_are_refused(client):
    plan_id = _plan("chat_budget_step_3")
    for _ in range(3):
        step(client, plan_id, "pricier")
    assert _budget(plan_id) == 4
    assert step(client, plan_id, "sideways").status_code == 422
    assert step(client, plan_id, user=MAYA).status_code == 403


# ── "Closer to me": the area becomes the person's home area, in code ──────────
SAM = str(sid("user", "sam"))                                         # brand-new: no home area saved


def test_closer_to_me_sets_the_area_to_the_home_area_in_the_profile(client):
    plan_id = _plan("chat_near_me_1")
    out = client.post(f"/api/plans/{plan_id}/area/near-me", params={"user_id": BESTE}).json()
    assert out["area"] == "South Loop" and out["changed"] == ["area_preference"]
    with session_scope() as s:
        assert s.get(Plan, uuid.UUID(plan_id)).area_preference == "South Loop"


def test_closer_to_me_without_a_home_area_changes_nothing_so_seatall_asks(client):
    rank_venues.func(venues=VENUES, config={"configurable": {"user_id": SAM, "thread_id": "chat_near_me_2"}})
    with session_scope() as s:
        plan_id = str(s.scalar(select(Plan.id).where(Plan.thread_id == "chat_near_me_2")))
    out = client.post(f"/api/plans/{plan_id}/area/near-me", params={"user_id": SAM}).json()
    assert out == {"area": None, "changed": []}


def test_search_can_be_narrowed_to_an_area(seeded, monkeypatch):
    from app.agents import tools
    seen = []
    monkeypatch.setattr(tools._places, "search_restaurants", lambda query, city, max_results: seen.append(query) or [])
    tools.search_places.func(vibe="lively", area="River North", config={"configurable": {"user_id": BESTE}})
    assert seen == ["lively restaurants in River North"]
