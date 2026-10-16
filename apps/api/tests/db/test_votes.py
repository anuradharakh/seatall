"""S8e gate: advisory voting — one changeable vote each, live vote cards, Book only for the organizer.

Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.tools import rank_venues, resolve_participants
from app.db.models import Conversation, GroupMember, Message, Plan, PlanParticipant
from app.db.session import session_scope
from scripts.seed import sid

ALBERTO = str(sid("user", "alberto"))
DIEGO = str(sid("user", "diego"))
CHAT = str(sid("group-chat", "dinner_duo"))
VENUES = [{"place_id": "v-a", "name": "Alpha", "address": "1 A St", "rating": 4.6},
          {"place_id": "v-b", "name": "Beta", "address": "2 B St", "rating": 4.2}]


@pytest.fixture(scope="module")
def client(seeded):
    from main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def plan(seeded):
    cfg = {"configurable": {"user_id": ALBERTO, "thread_id": CHAT}}
    resolve_participants.func(config=cfg, people_text="")
    opts = {v["name"]: v["option_id"] for v in rank_venues.func(venues=VENUES, config=cfg)["ranked_venues"]}
    with session_scope() as s:
        p = s.scalar(select(Plan).where(Plan.thread_id == CHAT))
        friend = s.scalar(select(PlanParticipant.user_id).where(PlanParticipant.plan_id == p.id, PlanParticipant.is_organizer.is_(False)))
        return {"id": str(p.id), "friend": str(friend), "A": opts["Alpha"], "B": opts["Beta"]}


def vote(client, plan, user, option):
    return client.post(f"/api/plans/{plan['id']}/votes", params={"user_id": user}, json={"option_id": option})


def vote_cards(plan):
    with session_scope() as s:
        return list(s.scalars(select(Message).where(Message.plan_id == uuid.UUID(plan["id"]), Message.card_type == "vote").order_by(Message.id)))


def test_first_vote_counts_and_posts_a_live_card_in_the_plan_thread(client, plan):
    r = vote(client, plan, ALBERTO, plan["A"])
    assert r.status_code == 200
    body = r.json()
    assert {o["name"]: o["votes"] for o in body["options"]} == {"Alpha": 1, "Beta": 0}
    assert (body["leading_option_ids"], body["voted"], body["eligible"], body["all_voted"]) == ([plan["A"]], 1, 2, False)
    assert body["my_vote"] == plan["A"]
    (card,) = vote_cards(plan)
    assert card.sender_type == "system" and "1 of 2 voted" in card.text and "Alpha" in card.text
    with session_scope() as s:
        assert s.get(Conversation, card.conversation_id).kind == "group"       # the group chat the plan was made in


def test_a_tie_leads_with_both_and_everyone_voting_is_announced(client, plan):
    body = vote(client, plan, plan["friend"], plan["B"]).json()
    assert set(body["leading_option_ids"]) == {plan["A"], plan["B"]} and body["all_voted"] is True
    assert "Everyone has voted" in vote_cards(plan)[-1].text


def test_changing_a_vote_moves_the_count_and_repeating_it_is_quiet(client, plan):
    body = vote(client, plan, plan["friend"], plan["A"]).json()
    assert {o["name"]: o["votes"] for o in body["options"]} == {"Alpha": 2, "Beta": 0} and body["leading_option_ids"] == [plan["A"]]
    before = len(vote_cards(plan))
    assert vote(client, plan, plan["friend"], plan["A"]).status_code == 200
    assert len(vote_cards(plan)) == before                                       # same vote: no new card


def test_only_the_organizer_sees_book_and_only_on_the_leader(client, plan):
    view = lambda user: client.get(f"/api/plans/{plan['id']}", params={"user_id": user}).json()
    assert view(ALBERTO)["book_option_ids"] == [plan["A"]] and view(ALBERTO)["my_vote"] == plan["A"]
    assert view(plan["friend"])["book_option_ids"] == [] and view(plan["friend"])["votes"]["voted"] == 2


def test_who_may_vote(client, plan):
    assert vote(client, plan, DIEGO, plan["A"]).status_code == 403               # not in the plan
    assert vote(client, plan, ALBERTO, str(uuid.uuid4())).status_code == 422     # not an option of this plan
    assert client.post(f"/api/plans/{uuid.uuid4()}/votes", params={"user_id": ALBERTO}, json={"option_id": plan["A"]}).status_code == 404
    with session_scope() as s:
        s.get(PlanParticipant, s.scalar(select(PlanParticipant.id).where(
            PlanParticipant.plan_id == uuid.UUID(plan["id"]), PlanParticipant.user_id == uuid.UUID(plan["friend"])))).response_status = "declined"
    assert vote(client, plan, plan["friend"], plan["B"]).status_code == 403      # declined people don't vote


def test_a_plan_from_a_private_chat_posts_vote_cards_in_its_own_thread(client, seeded):
    from app.persistence.plans import record_participants
    BESTE = str(sid("user", "beste"))
    cfg = {"configurable": {"user_id": ALBERTO, "thread_id": "private-chat-9"}}
    record_participants("private-chat-9", ALBERTO, None, [ALBERTO, BESTE])
    opt = rank_venues.func(venues=VENUES, config=cfg)["ranked_venues"][0]["option_id"]
    with session_scope() as s:
        private = {"id": str(s.scalar(select(Plan.id).where(Plan.thread_id == "private-chat-9")))}
    assert vote(client, private, BESTE, opt).status_code == 200
    (card,) = vote_cards(private)
    with session_scope() as s:
        assert s.get(Conversation, card.conversation_id).kind == "plan"


def test_a_booked_plan_is_closed_for_voting(client, plan):
    with session_scope() as s:
        s.get(Plan, uuid.UUID(plan["id"])).status = "booked"
    assert vote(client, plan, ALBERTO, plan["B"]).status_code == 409
