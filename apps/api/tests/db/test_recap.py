"""The recap card end to end (R3): a past plan's recap is made once (caption + picture kept in Postgres) and posted as a card in
the group's chat; only people in the plan can ask for it or see it; not before the day, not for a cancelled plan; a failed picture
saves and posts nothing (a fake image model and a fake Gemini; no network).

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.models import Booking, Message, Plan, PlanOption, PlanRecap
from app.db.session import session_scope
from app.persistence import plans as plan_store
from app.services import recap
from app.social import service as social
from scripts.seed import sid

BESTE, ANU, ALBERTO = (str(sid("user", h)) for h in ("beste", "anu", "alberto"))
PNG = b"\x89PNG\r\n\x1a\n" + b"recap-test-picture" * 20


class FakeLLM:
    def invoke(self, prompt):
        return "Three friends, one table, zero leftovers."


@pytest.fixture
def client(seeded):
    return TestClient(__import__("main").app)


@pytest.fixture
def drawn(monkeypatch):
    """The image model and Gemini replaced; `calls` counts the pictures asked for."""
    calls = []
    monkeypatch.setattr(recap, "generate_image", lambda prompt: (calls.append(prompt), (PNG, "image/png", "fake-image-model"))[1])
    monkeypatch.setattr("app.agents.model.build_llm", lambda temperature=0.3: FakeLLM())
    return calls


def past_group_plan(past=True, booked=True):
    group = social.create_group(BESTE, f"Recap test {uuid.uuid4().hex[:6]}", [ANU])
    plan_store.record_participants(group["conversation_id"], BESTE, group["id"], [BESTE, ANU])
    pid = plan_store.current_plan_id(group["conversation_id"])
    with session_scope() as s:
        plan = s.get(Plan, uuid.UUID(pid))
        start = datetime.now(timezone.utc) + (timedelta(days=-3) if past else timedelta(days=3))
        plan.start_at, plan.subcategory = start, "restaurant"
        plan_store.save_options(s, plan, [{"place_id": "recap-aba", "name": "Aba", "group_match_score": 80, "match_reasons": []}])
        opt = s.scalar(select(PlanOption).where(PlanOption.plan_id == plan.id))
        if booked:
            plan.status, plan.selected_option_id = "booked", opt.id
            s.add(Booking(plan_id=plan.id, option_id=opt.id, booked_by=uuid.UUID(BESTE), status="confirmed", start_at=start, party_size=2,
                          booking_phone_e164="+13125550100", idempotency_key=f"recap-{uuid.uuid4().hex}", confirmation_number="SA-RECAP2"))
    return pid, group["conversation_id"]


def cards(conversation_id):
    with session_scope() as s:
        return list(s.execute(select(Message.text, Message.card, Message.sender_type).where(
            Message.conversation_id == uuid.UUID(conversation_id), Message.card_type == "recap")).all())


def test_a_recap_is_made_saved_and_posted_as_a_card_in_the_group_chat(client, drawn):
    pid, chat = past_group_plan()
    r = client.post(f"/api/plans/{pid}/recap", params={"user_id": BESTE})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["caption"] == "Three friends, one table, zero leftovers." and body["created"] is True and body["kind"] == "recap"
    assert body["image_url"] == f"/api/plans/{pid}/recap/image"
    assert len(drawn) == 1 and "exactly 2 cartoon friends" in drawn[0] and "Aba" in drawn[0]
    with session_scope() as s:
        row = s.scalar(select(PlanRecap).where(PlanRecap.plan_id == uuid.UUID(pid)))
        assert bytes(row.image) == PNG and row.image_mime == "image/png" and row.image_model == "fake-image-model"
        assert str(row.created_by) == BESTE
    (text, card, sender), = cards(chat)                                    # one card, SeatAll's own, in the group's chat
    assert sender == "agent" and text == body["caption"] and card == {"recap_id": body["id"], "plan_id": pid, "kind": "recap", "caption": body["caption"]}
    img = client.get(body["image_url"], params={"user_id": ANU})            # anyone in the plan sees the picture
    assert img.status_code == 200 and img.content == PNG and img.headers["content-type"] == "image/png"
    assert client.get(f"/api/plans/{pid}/recap", params={"user_id": ANU}).json()["caption"] == body["caption"]


def test_a_second_request_returns_the_first_and_pays_for_nothing(client, drawn):
    pid, chat = past_group_plan()
    first = client.post(f"/api/plans/{pid}/recap", params={"user_id": BESTE}).json()
    again = client.post(f"/api/plans/{pid}/recap", params={"user_id": ANU}).json()
    assert again["id"] == first["id"] and again["created"] is False
    assert len(drawn) == 1 and len(cards(chat)) == 1
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(PlanRecap).where(PlanRecap.plan_id == uuid.UUID(pid))) == 1


def test_only_people_in_the_plan_and_only_a_booked_or_past_plan(client, drawn):
    pid, _ = past_group_plan()
    for call in (lambda: client.post(f"/api/plans/{pid}/recap", params={"user_id": ALBERTO}),
                 lambda: client.get(f"/api/plans/{pid}/recap", params={"user_id": ALBERTO}),
                 lambda: client.get(f"/api/plans/{pid}/recap/image", params={"user_id": ALBERTO})):
        assert call().status_code == 403                                   # not in the plan
    assert client.get(f"/api/plans/{pid}/recap", params={"user_id": BESTE}).status_code == 404       # none yet
    assert client.get(f"/api/plans/{pid}/recap/image", params={"user_id": BESTE}).status_code == 404
    future, _ = past_group_plan(past=False, booked=False)
    assert client.post(f"/api/plans/{future}/recap", params={"user_id": BESTE}).status_code == 422   # not booked, the day has not come
    with session_scope() as s:
        s.get(Plan, uuid.UUID(pid)).status = "cancelled"
    assert client.post(f"/api/plans/{pid}/recap", params={"user_id": BESTE}).status_code == 422      # cancelled
    assert not drawn                                                                                  # nothing was ever drawn


def test_a_failed_picture_saves_and_posts_nothing(client, monkeypatch):
    pid, chat = past_group_plan()

    def boom(prompt):
        raise recap.RecapUnavailable("model down")
    monkeypatch.setattr(recap, "generate_image", boom)
    monkeypatch.setattr("app.agents.model.build_llm", lambda temperature=0.3: FakeLLM())
    r = client.post(f"/api/plans/{pid}/recap", params={"user_id": BESTE})
    assert r.status_code == 503 and "try again" in r.json()["detail"].lower()
    assert cards(chat) == []
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(PlanRecap).where(PlanRecap.plan_id == uuid.UUID(pid))) == 0


def test_a_booked_plan_still_to_come_gets_a_preview_that_the_recap_replaces_after_the_day(client, drawn):
    pid, chat = past_group_plan(past=False)                                # booked, three days from now
    first = client.post(f"/api/plans/{pid}/recap", params={"user_id": BESTE}).json()
    assert first["kind"] == "preview" and first["created"] is True
    assert "looking forward to" in drawn[0] and "before an outing" not in drawn[0]
    (_, card, _), = cards(chat)
    assert card["kind"] == "preview"
    same = client.post(f"/api/plans/{pid}/recap", params={"user_id": ANU}).json()
    assert same["id"] == first["id"] and same["created"] is False and len(drawn) == 1     # one card, paid once
    with session_scope() as s:                                             # the night has happened
        plan = s.get(Plan, uuid.UUID(pid))
        plan.start_at = datetime.now(timezone.utc) - timedelta(days=1)
        for b in s.scalars(select(Booking).where(Booking.plan_id == plan.id)):
            b.start_at = plan.start_at
    later = client.post(f"/api/plans/{pid}/recap", params={"user_id": ANU}).json()
    assert later["kind"] == "recap" and later["created"] is True and later["id"] == first["id"] and len(drawn) == 2
    assert "enjoying" in drawn[1]
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(PlanRecap).where(PlanRecap.plan_id == uuid.UUID(pid))) == 1
        assert s.scalar(select(PlanRecap.kind).where(PlanRecap.plan_id == uuid.UUID(pid))) == "recap"
    assert [c[1]["kind"] for c in cards(chat)] == ["preview", "recap"]       # both were said in the chat
    again = client.post(f"/api/plans/{pid}/recap", params={"user_id": BESTE}).json()
    assert again["created"] is False and len(drawn) == 2                     # the recap is not replaced


def test_a_preview_caption_looks_forward():
    f = {"party": 4, "place": "Aba", "weekday": "Friday", "outing": "restaurant", "occasion": None, "is_event": False}
    assert recap.fallback_caption(f, "preview") == "4 friends at Aba on a Friday. It is going to be a good one."
    assert "future tense" in recap._prompt(f, "preview") and "future tense" not in recap._prompt(f)
