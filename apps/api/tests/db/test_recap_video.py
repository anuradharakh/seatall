"""The card's clip, started and finished in two steps (a fake Veo; no network): asking starts one job and keeps its name, each check asks
again and keeps the clip when done, a second ask pays for nothing, only people in the plan, only once the card exists, a failure can be
asked again, a stuck job gives up, the clip plays in pieces (Range), a replaced card loses its clip, and it can be switched off.

Run with local Postgres up:  make test-db
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.models import PlanRecap, PlanRecapVideo
from app.db.session import session_scope
from app.services import recap, recap_video
from tests.db.test_recap import ALBERTO, ANU, BESTE, FakeLLM, PNG, past_group_plan  # noqa: F401  (fixtures and helpers shared with the card tests)

MP4 = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 8


@pytest.fixture
def client(seeded):
    return TestClient(__import__("main").app)


@pytest.fixture
def veo(monkeypatch):
    """A fake Veo: `starts` lists the pictures it was asked to animate, `state` is what a check finds."""
    box = {"starts": [], "polls": [], "state": ("making", None, None, None)}
    monkeypatch.setattr(recap, "generate_image", lambda prompt: (PNG, "image/png", "fake-image-model"))
    monkeypatch.setattr("app.agents.model.build_llm", lambda temperature=0.3: FakeLLM())
    monkeypatch.setattr(recap_video, "start_operation", lambda image, mime: (box["starts"].append(image), f"op-{len(box['starts'])}")[1])
    monkeypatch.setattr(recap_video, "poll_operation", lambda name: (box["polls"].append(name), box["state"])[1])
    monkeypatch.delenv("SEATALL_RECAP_VIDEO", raising=False)
    return box


def card(client, past=True):
    pid, chat = past_group_plan(past=past)
    assert client.post(f"/api/plans/{pid}/recap", params={"user_id": BESTE}).status_code == 200
    return pid


def videos(s, pid):
    """This plan's clip rows (the test database is shared, so never count everything)."""
    return list(s.scalars(select(PlanRecapVideo).join(PlanRecap, PlanRecap.id == PlanRecapVideo.recap_id)
                          .where(PlanRecap.plan_id == uuid.UUID(pid))))


def post(client, pid, who=BESTE):
    return client.post(f"/api/plans/{pid}/recap/video", params={"user_id": who})


def check(client, pid, who=ANU):
    return client.get(f"/api/plans/{pid}/recap/video", params={"user_id": who})


def test_asking_starts_one_job_and_a_second_ask_pays_for_nothing(client, veo):
    pid = card(client)
    assert check(client, pid).json() == {"enabled": True, "status": "none"}
    r = post(client, pid)
    assert r.status_code == 200 and r.json()["status"] == "making" and r.json()["seconds"] == recap_video.SECONDS
    assert veo["starts"] == [PNG]                                       # the card's own picture is what is animated
    assert post(client, pid, ANU).json()["status"] == "making" and len(veo["starts"]) == 1
    with session_scope() as s:
        row, = videos(s, pid)
        assert row.operation == "op-1" and row.video is None and str(row.requested_by) == BESTE


def test_each_check_asks_veo_and_the_clip_is_kept_when_done(client, veo):
    pid = card(client)
    post(client, pid)
    assert check(client, pid).json()["status"] == "making" and veo["polls"] == ["op-1"]
    veo["state"] = ("done", MP4, "video/mp4", None)
    done = check(client, pid).json()
    assert done["status"] == "ready" and done["url"] == f"/api/plans/{pid}/recap/video/file"
    n = len(veo["polls"])
    assert check(client, pid, BESTE).json()["status"] == "ready" and len(veo["polls"]) == n      # ready: Veo is not asked again
    with session_scope() as s:
        row, = videos(s, pid)
        assert bytes(row.video) == MP4 and row.operation is None and row.finished_at is not None
    f = client.get(done["url"], params={"user_id": ANU})
    assert f.status_code == 200 and f.content == MP4 and f.headers["content-type"] == "video/mp4" and f.headers["accept-ranges"] == "bytes"


def test_the_clip_plays_in_pieces(client, veo):
    pid = card(client)
    post(client, pid)
    veo["state"] = ("done", MP4, "video/mp4", None)
    url = check(client, pid).json()["url"]
    part = client.get(url, params={"user_id": BESTE}, headers={"Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == MP4[10:20] and part.headers["content-range"] == f"bytes 10-19/{len(MP4)}"
    tail = client.get(url, params={"user_id": BESTE}, headers={"Range": "bytes=-5"})
    assert tail.status_code == 206 and tail.content == MP4[-5:]
    rest = client.get(url, params={"user_id": BESTE}, headers={"Range": f"bytes={len(MP4) - 3}-"})
    assert rest.status_code == 206 and rest.content == MP4[-3:]
    assert client.get(url, params={"user_id": BESTE}, headers={"Range": "bytes=999999-"}).status_code == 416


def test_a_failed_clip_says_why_and_can_be_asked_again(client, veo):
    pid = card(client)
    post(client, pid)
    veo["state"] = ("failed", None, None, "the model made no clip")
    r = check(client, pid).json()
    assert r["status"] == "failed" and r["error"] == "the model made no clip"
    assert client.get(f"/api/plans/{pid}/recap/video/file", params={"user_id": BESTE}).status_code == 404
    veo["state"] = ("making", None, None, None)
    again = post(client, pid).json()
    assert again["status"] == "making" and len(veo["starts"]) == 2          # a failure may be tried again
    with session_scope() as s:
        assert len(videos(s, pid)) == 1


def test_a_start_that_cannot_be_made_says_so_and_leaves_a_failed_row(client, veo, monkeypatch):
    pid = card(client)

    def boom(image, mime):
        raise recap.RecapUnavailable("model down")
    monkeypatch.setattr(recap_video, "start_operation", boom)
    r = post(client, pid)
    assert r.status_code == 503 and "try again" in r.json()["detail"].lower()
    assert check(client, pid).json()["status"] == "failed"


def test_a_stuck_job_gives_up(client, veo):
    pid = card(client)
    post(client, pid)
    with session_scope() as s:
        row, = videos(s, pid)
        row.created_at = datetime.now(timezone.utc) - timedelta(minutes=recap_video.STALE_MINUTES + 1)
    r = check(client, pid).json()
    assert r["status"] == "failed" and "too long" in r["error"] and veo["polls"] == []


def test_only_people_in_the_plan_and_only_once_the_card_exists(client, veo):
    pid, _ = past_group_plan()
    assert post(client, pid).status_code == 422                              # no card yet: nothing to animate
    assert client.post(f"/api/plans/{pid}/recap", params={"user_id": BESTE}).status_code == 200
    for call in (lambda: post(client, pid, ALBERTO), lambda: check(client, pid, ALBERTO),
                 lambda: client.get(f"/api/plans/{pid}/recap/video/file", params={"user_id": ALBERTO})):
        assert call().status_code == 403
    assert client.get(f"/api/plans/{pid}/recap/video/file", params={"user_id": BESTE}).status_code == 404     # none yet
    assert not veo["starts"]


def test_the_clip_can_be_switched_off(client, veo, monkeypatch):
    pid = card(client)
    monkeypatch.setenv("SEATALL_RECAP_VIDEO", "off")
    assert check(client, pid).json() == {"enabled": False, "status": "none"}
    assert post(client, pid).status_code == 422 and not veo["starts"]


def test_the_recap_that_replaces_a_preview_takes_the_old_clip_away(client, veo):
    pid, _ = past_group_plan(past=False)                                     # booked, still to come
    assert client.post(f"/api/plans/{pid}/recap", params={"user_id": BESTE}).json()["kind"] == "preview"
    post(client, pid)
    veo["state"] = ("done", MP4, "video/mp4", None)
    assert check(client, pid).json()["status"] == "ready"
    from app.db.models import Booking, Plan
    with session_scope() as s:                                               # the night has happened
        plan = s.get(Plan, uuid.UUID(pid))
        plan.start_at = datetime.now(timezone.utc) - timedelta(days=1)
        for b in s.scalars(select(Booking).where(Booking.plan_id == plan.id)):
            b.start_at = plan.start_at
    assert client.post(f"/api/plans/{pid}/recap", params={"user_id": ANU}).json()["kind"] == "recap"
    assert check(client, pid).json() == {"enabled": True, "status": "none"}   # the old clip animated the old picture
    with session_scope() as s:
        assert videos(s, pid) == []
        assert s.scalar(select(func.count()).select_from(PlanRecap).where(PlanRecap.plan_id == uuid.UUID(pid))) == 1
