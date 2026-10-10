"""S7c gate: tables are checked and booked through apps/fake_booking, guarded by the plan tables.

Starts the real demo provider on a free port (needs `make booking` run once to create its venv).
Run with local Postgres up:  make test-db
"""

import os
import socket
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
import requests
from sqlalchemy import select

from app.agents.tools import book_reservation, check_table_availability, rank_venues
from app.db.models import Booking, Plan
from app.db.session import session_scope
from app.services import clock
from scripts.seed import sid
from tests.db.confirm import confirm_flow, later

PROVIDER_DIR = Path(__file__).resolve().parents[3] / "fake_booking"
ALBERTO = str(sid("user", "alberto"))
BESTE = str(sid("user", "beste"))
CHAT = "booking-chat-1"          # a private chat of Alberto's
CHEAP = {"place_id": "pl-cheap", "name": "Cheap Eats", "address": "1 A St", "rating": 4.4, "price_level": "PRICE_LEVEL_MODERATE"}
FANCY = {"place_id": "pl-fancy", "name": "Fancy Place", "address": "2 B St", "rating": 4.7, "price_level": "PRICE_LEVEL_EXPENSIVE"}
DAY = (clock.today_in("America/Chicago") + timedelta(days=2)).isoformat()


@pytest.fixture(scope="module")
def provider(monkeypatch_module):
    py = PROVIDER_DIR / ".venv" / "bin" / "python"
    if not py.exists():
        pytest.skip("demo provider venv missing — run `make booking` once")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # The provider keeps its state in Postgres: point it at the test database, never the dev one.
    env = {
        **os.environ,
        "BOOKING_ENV": "local",
        "BOOKING_API_KEY": "test-service-key",     # the provider refuses callers without it
        "BOOKING_DATABASE_URL": os.getenv("TEST_BOOKING_DATABASE_URL", "postgresql+psycopg://booking_app:booking_app@localhost:5432/seatall_test"),
        "BOOKING_ADMIN_DATABASE_URL": os.getenv("TEST_BOOKING_ADMIN_DATABASE_URL", "postgresql+psycopg://seatall:seatall@localhost:5432/seatall_test"),
    }
    for step in (["-m", "scripts.setup_database"], ["-m", "alembic", "upgrade", "head"]):
        subprocess.run([str(py), *step], cwd=PROVIDER_DIR, env=env, check=True, capture_output=True)
    proc = subprocess.Popen([str(py), "-m", "uvicorn", "main:app", "--port", str(port)], cwd=PROVIDER_DIR, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            if requests.get(url + "/health", timeout=1).ok:
                break
        except requests.RequestException:
            time.sleep(0.5)
    else:
        proc.kill()
        pytest.fail("demo provider did not start")
    assert requests.get(url + "/v1/venues", timeout=5).status_code == 401      # no key, no service
    requests.post(url + "/v1/debug/reset", headers={"X-Service-Key": "test-service-key"}, timeout=5).raise_for_status()
    monkeypatch_module.setenv("BOOKING_PROVIDER_URL", url)
    monkeypatch_module.setenv("BOOKING_PROVIDER_KEY", "test-service-key")   # the backend's client sends it
    yield url
    proc.terminate()


@pytest.fixture(scope="module")
def monkeypatch_module():
    with pytest.MonkeyPatch.context() as mp:
        yield mp


def cfg(user=ALBERTO, chat=CHAT):
    return {"configurable": {"user_id": user, "thread_id": chat}}


@pytest.fixture(scope="module")
def options(seeded, provider):
    out = rank_venues.func(venues=[FANCY, CHEAP], config=cfg())["ranked_venues"]
    return {v["name"]: v["option_id"] for v in out}


def check(option, time_of_day="6:30pm", party_size=4, date=DAY):
    return check_table_availability.func(option_id=option, date=date, time_of_day=time_of_day, party_size=party_size, config=cfg())


def book(option, user=ALBERTO, **kw):
    """Book the way a conversation does: the tool proposes, the person says yes, the same call goes through."""
    args = dict(date=DAY, time_of_day="6:30pm", party_size=4, phone="312-555-0101")
    return confirm_flow(book_reservation, cfg(user), option_id=option, **{**args, **kw})


def test_check_table_statuses(options):
    opt = options["Cheap Eats"]
    assert check(opt)["status"] == "available"
    full = check(opt, time_of_day="7pm")                       # nearest slot is 30 min away
    assert full["status"] == "slot_full" and "18:30" in full["alternatives"]
    assert check(opt, time_of_day=None)["status"] == "needs_time"
    assert check(opt, party_size=12)["status"] == "party_over_max"
    assert check(opt, date="2020-01-01")["status"] == "closed"
    assert check("not-an-option")["status"] == "error"


def test_booking_guardrails(options):
    opt = options["Cheap Eats"]
    first = book_reservation.func(option_id=opt, date=DAY, time_of_day="6:30pm", party_size=4, phone="312-555-0101", confirmed=True, config=cfg())
    assert first["reason"] == "needs_confirmation" and first["booked"] is False        # even with confirmed=True the first call never books
    assert book(opt, user=BESTE)["reason"] == "not_organizer"            # not this plan's organizer
    assert book("00000000-0000-0000-0000-000000000000")["reason"] == "unknown_option"
    assert book(opt, phone=None)["missing"] == ["phone"]
    assert book(opt, time_of_day="7pm")["reason"] == "slot_full"
    assert book(opt, date="2020-01-01")["reason"] == "date_in_past"
    with session_scope() as s:
        assert s.query(Booking).count() == 0                              # nothing leaked through


def test_policy_must_be_accepted_then_booking_is_recorded(options):
    fancy = options["Fancy Place"]
    proposal = book_reservation.func(option_id=fancy, date=DAY, time_of_day="6:30pm", party_size=4, phone="312-555-0101", config=cfg())
    assert proposal["reason"] == "needs_confirmation" and "$20 fee" in proposal["confirmation"]["summary"]   # the fee is in what they approve

    done = book(fancy)
    assert done["booked"] is True and done["confirmation_code"] and done["time"] == "18:30"

    with session_scope() as s:
        (b,) = s.scalars(select(Booking)).all()
        plan = s.get(Plan, b.plan_id)
        assert (b.status, b.provider, b.party_size, b.booking_phone_e164) == ("confirmed", "mock", 4, "+13125550101")
        assert b.confirmation_number == done["confirmation_code"] and b.external_ref and b.provider_hold_id
        assert b.cancellation_policy["fee_cents"] == 2000 and b.idempotency_key
        assert plan.status == "booked" and str(plan.selected_option_id) == fancy and plan.start_at == b.start_at

    assert book(fancy)["reason"] == "plan_already_booked"


def test_no_policy_venue_books_without_acceptance(options, seeded):
    chat = "booking-chat-2"
    opt = {v["name"]: v["option_id"] for v in rank_venues.func(venues=[CHEAP], config=cfg(chat=chat))["ranked_venues"]}["Cheap Eats"]
    out = confirm_flow(book_reservation, cfg(chat=chat), option_id=opt, date=DAY, time_of_day="20:00", party_size=2,
                       phone="+1 (312) 555-0199")
    assert out["booked"] is True and out["cancellation_policy"] is None
    with session_scope() as s:
        assert s.scalar(select(Booking.cancellation_policy).where(Booking.external_ref.is_not(None), Booking.party_size == 2)) is None


def test_provider_down_is_reported_not_raised(options, monkeypatch):
    monkeypatch.setenv("BOOKING_PROVIDER_URL", "http://127.0.0.1:1")
    assert check(options["Cheap Eats"])["status"] == "timeout"
    assert book(options["Cheap Eats"])["reason"] in ("timeout", "plan_already_booked")


# ── S7d: cancel ──────────────────────────────────────────────────────────────
from app.agents.tools import cancel_booking          # noqa: E402
from app.db.models import Message                    # noqa: E402
from app.services import booking_provider            # noqa: E402


def test_cancel_previews_the_policy_and_fee_before_anything_changes(options, monkeypatch):
    assert cancel_booking.func(confirmed=False, config=cfg(BESTE))["reason"] == "not_organizer"

    early = cancel_booking.func(confirmed=False, config=cfg())
    assert early["needs_confirmation"] and early["fee_cents"] == 0 and early["cancellation_policy"]["fee_cents"] == 2000

    real = booking_provider.get_reservation
    monkeypatch.setattr(booking_provider, "get_reservation",
                        lambda rid: {**real(rid), "free_cancellation_until": "2020-01-01T00:00:00Z"})
    assert cancel_booking.func(confirmed=False, config=cfg())["fee_cents"] == 2000     # inside the late window
    with session_scope() as s:
        assert s.query(Booking).filter_by(status="confirmed").count() == 2             # preview changed nothing


def test_confirmed_cancel_updates_booking_plan_and_posts_a_system_message(options):
    first = cancel_booking.func(config=cfg())
    assert first["needs_confirmation"] is True and first.get("cancelled") is not True       # asking to cancel never cancels
    out = confirm_flow(cancel_booking, cfg())
    assert out["cancelled"] is True and out["venue_name"] == "Fancy Place"
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == CHAT, Plan.status == "cancelled"))
        b = s.scalar(select(Booking).where(Booking.plan_id == plan.id))
        assert (b.status, b.cancelled_reason, plan.status) == ("cancelled", "by_user", "cancelled") and plan.cancelled_at
        texts = [m.text for m in s.scalars(select(Message).where(Message.plan_id == plan.id, Message.sender_type == "system").order_by(Message.id))]
        assert "booked Fancy Place" in texts[0] and "cancelled" in texts[1]             # booked, then cancelled, in the thread
    assert cancel_booking.func(confirmed=True, config=cfg())["reason"] == "no_plan"    # nothing left to cancel

    # the chat can plan and book again
    again = rank_venues.func(venues=[CHEAP], config=cfg())["ranked_venues"][0]["option_id"]
    assert book(again, time_of_day="8pm")["booked"] is True


def test_cancel_endpoint_is_organizer_only_and_previews_without_confirm(options):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == "booking-chat-2"))
    url = f"/api/plans/{plan.id}/cancel"
    assert client.post(url, params={"user_id": BESTE, "confirm": True}).status_code == 403
    assert client.post(url, params={"user_id": ALBERTO}).json()["needs_confirmation"] is True
    assert client.post(url, params={"user_id": ALBERTO, "confirm": True}).json()["cancelled"] is True
    assert client.post(url, params={"user_id": ALBERTO, "confirm": True}).status_code == 404


# ── T13: everyone in the plan hears about it ─────────────────────────────────
def test_booking_and_cancelling_notify_the_other_people_and_post_to_the_chat(options, seeded):
    from app.db.models import Message, Notification
    from app.persistence.plans import record_participants
    chat = "booking-chat-3"
    record_participants(chat, ALBERTO, None, [ALBERTO, BESTE])
    opt = rank_venues.func(venues=[CHEAP], config=cfg(chat=chat))["ranked_venues"][0]["option_id"]
    out = confirm_flow(book_reservation, cfg(chat=chat), option_id=opt, date=DAY, time_of_day="6:30pm", party_size=2,
                       phone="312-555-0101")
    assert out["booked"] is True

    with session_scope() as s:
        note = s.scalars(select(Notification).where(Notification.type == "booking_confirmed",
                                                    Notification.plan_id == s.scalar(select(Plan.id).where(Plan.thread_id == chat)))).all()
        assert [(str(n.user_id), n.plan_id is not None) for n in note] == [(BESTE, True)]       # Beste, not the booker
        assert out["confirmation_code"] in note[0].body and "Alberto booked Cheap Eats" in note[0].body
        plan_id = s.scalar(select(Plan.id).where(Plan.thread_id == chat))
        system = s.scalars(select(Message).where(Message.plan_id == plan_id, Message.sender_type == "system")).all()
        assert len(system) == 1 and "Alberto booked Cheap Eats" in system[0].text                  # posted in the chat thread

    confirm_flow(cancel_booking, cfg(chat=chat))
    with session_scope() as s:
        assert [str(n.user_id) for n in s.scalars(select(Notification).where(
            Notification.type == "booking_cancelled", Notification.plan_id == s.scalar(select(Plan.id).where(Plan.thread_id == chat))))] == [BESTE]
