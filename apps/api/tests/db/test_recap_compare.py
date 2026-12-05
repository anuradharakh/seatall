"""Compare the two ways of drawing the friends, then pick one (a fake image model and a fake Gemini; no network): one tap draws both and
keeps them, tapping again pays nothing, picking makes one the plan's card (replacing the old card and its clip) and posts it in the chat,
the other is deleted, only people in the plan, only a booked or past plan, and a failed picture keeps nothing.

Run with local Postgres up:  make test-db
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.models import Plan, PlanRecap, PlanRecapCandidate, PlanRecapVideo
from app.db.session import session_scope
from app.services import recap, recap_video
from tests.db.test_recap import ALBERTO, ANU, BESTE, FakeLLM, cards, past_group_plan

NEUTRAL, ORIGINAL = b"\x89PNG\r\n\x1a\n" + b"neutral-picture" * 20, b"\x89PNG\r\n\x1a\n" + b"original-picture" * 20


@pytest.fixture
def client(seeded):
    return TestClient(__import__("main").app)


@pytest.fixture
def drawn(monkeypatch):
    """The image model replaced: a different picture for each way of drawing; `calls` records the prompts."""
    calls = []

    def draw(prompt):
        calls.append(prompt)
        return (NEUTRAL if "gender-neutral" in prompt else ORIGINAL), "image/png", "fake-image-model"
    monkeypatch.setattr(recap, "generate_image", draw)
    monkeypatch.setattr("app.agents.model.build_llm", lambda temperature=0.3: FakeLLM())
    return calls


def compare(client, pid, who=BESTE):
    return client.post(f"/api/plans/{pid}/recap/compare", params={"user_id": who})


def pick(client, pid, characters, who=BESTE):
    return client.post(f"/api/plans/{pid}/recap/pick", params={"user_id": who}, json={"characters": characters})


def candidates(s, pid):
    return list(s.scalars(select(PlanRecapCandidate).where(PlanRecapCandidate.plan_id == uuid.UUID(pid))))


def test_one_tap_draws_both_ways_and_keeps_them_to_pick_from(client, drawn):
    pid, _ = past_group_plan(past=False)                                      # booked, still to come
    r = compare(client, pid)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [c["characters"] for c in body["candidates"]] == ["neutral", "original"] and body["has_card"] is False
    assert [c["label"] for c in body["candidates"]] == ["Neutral", "Original"] and body["default"] == "neutral"
    assert {c["caption"] for c in body["candidates"]} == {"Three friends, one table, zero leftovers."}   # one caption for both
    assert len(drawn) == 2 and sum("gender-neutral" in p for p in drawn) == 1 and all("exactly 2 cartoon friends" in p for p in drawn)
    for c, expected in (("neutral", NEUTRAL), ("original", ORIGINAL)):
        img = client.get(f"/api/plans/{pid}/recap/candidates/{c}/image", params={"user_id": ANU})
        assert img.status_code == 200 and img.content == expected                # anyone in the plan sees them
    assert client.get(f"/api/plans/{pid}/recap/candidates", params={"user_id": ANU}).json()["candidates"] == body["candidates"]
    with session_scope() as s:                                                  # nothing is a card yet
        assert s.scalar(select(func.count()).select_from(PlanRecap).where(PlanRecap.plan_id == uuid.UUID(pid))) == 0


def test_tapping_again_returns_the_same_two_and_pays_nothing(client, drawn):
    pid, _ = past_group_plan(past=False)
    first = compare(client, pid).json()
    again = compare(client, pid, ANU).json()
    assert again["candidates"] == first["candidates"] and len(drawn) == 2


def test_picking_one_makes_it_the_card_posts_it_and_throws_the_other_away(client, drawn):
    pid, chat = past_group_plan(past=False)
    compare(client, pid)
    r = pick(client, pid, "original")
    assert r.status_code == 200 and r.json()["created"] is True and r.json()["kind"] == "preview"
    with session_scope() as s:
        row = s.scalar(select(PlanRecap).where(PlanRecap.plan_id == uuid.UUID(pid)))
        assert bytes(row.image) == ORIGINAL and row.caption == "Three friends, one table, zero leftovers."
        assert candidates(s, pid) == []                                         # the other is gone
    (_, card, sender), = cards(chat)
    assert sender == "agent" and card["kind"] == "preview" and card["plan_id"] == pid
    assert client.get(f"/api/plans/{pid}/recap/image", params={"user_id": ANU}).content == ORIGINAL
    assert client.get(f"/api/plans/{pid}/recap/candidates", params={"user_id": ANU}).json()["candidates"] == []


def test_picking_replaces_the_current_card_and_takes_its_clip_away(client, drawn, monkeypatch):
    pid, chat = past_group_plan(past=False)
    assert client.post(f"/api/plans/{pid}/recap", params={"user_id": BESTE}).json()["created"] is True   # the card made the usual way
    monkeypatch.setattr(recap_video, "start_operation", lambda image, mime: "op-1")
    assert client.post(f"/api/plans/{pid}/recap/video", params={"user_id": BESTE}).json()["status"] == "making"
    assert compare(client, pid).json()["has_card"] is True
    out = pick(client, pid, "neutral").json()
    assert out["created"] is True
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(PlanRecap).where(PlanRecap.plan_id == uuid.UUID(pid))) == 1   # still one card
        assert bytes(s.scalar(select(PlanRecap.image).where(PlanRecap.plan_id == uuid.UUID(pid)))) == NEUTRAL
        assert s.scalar(select(func.count()).select_from(PlanRecapVideo).join(PlanRecap, PlanRecap.id == PlanRecapVideo.recap_id)
                        .where(PlanRecap.plan_id == uuid.UUID(pid))) == 0                                               # the old clip is gone
    assert len(cards(chat)) == 2                                               # the first card and the picked one were both said


def test_only_people_in_the_plan_and_only_a_booked_or_past_plan(client, drawn):
    pid, _ = past_group_plan(past=False)
    assert compare(client, pid, ALBERTO).status_code == 403
    assert pick(client, pid, "neutral", ALBERTO).status_code == 403
    assert client.get(f"/api/plans/{pid}/recap/candidates", params={"user_id": ALBERTO}).status_code == 403
    assert pick(client, pid, "neutral").status_code == 404                     # nothing drawn yet
    assert client.get(f"/api/plans/{pid}/recap/candidates/neutral/image", params={"user_id": BESTE}).status_code == 404
    unbooked, _ = past_group_plan(past=False, booked=False)
    assert compare(client, unbooked).status_code == 422
    with session_scope() as s:
        s.get(Plan, uuid.UUID(pid)).status = "cancelled"
    assert compare(client, pid).status_code == 422
    assert not drawn


def test_an_unknown_way_is_refused_and_a_failed_picture_keeps_nothing(client, drawn, monkeypatch):
    pid, _ = past_group_plan(past=False)
    compare(client, pid)
    assert pick(client, pid, "nonsense").status_code == 404
    other, _ = past_group_plan(past=False)

    def boom(prompt):
        if "gender-neutral" not in prompt:
            raise recap.RecapUnavailable("model down")
        return NEUTRAL, "image/png", "fake-image-model"
    monkeypatch.setattr(recap, "generate_image", boom)
    r = compare(client, other)
    assert r.status_code == 503 and "try again" in r.json()["detail"].lower()
    with session_scope() as s:
        assert candidates(s, other) == []                                       # one failed: neither is kept
