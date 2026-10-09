"""S7c gate: tables are checked and booked through apps/fake_booking, guarded by the plan tables.

Starts the real demo provider on a free port (needs `make booking` run once to create its venv).
Run with local Postgres up:  make test-db
"""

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
    proc = subprocess.Popen([str(py), "-m", "uvicorn", "main:app", "--port", str(port)], cwd=PROVIDER_DIR,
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
    monkeypatch_module.setenv("BOOKING_PROVIDER_URL", url)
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
    args = dict(date=DAY, time_of_day="6:30pm", party_size=4, confirmed=True, phone="312-555-0101")
    return book_reservation.func(option_id=option, config=cfg(user), **{**args, **kw})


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
    assert book(opt, confirmed=False)["reason"] == "not_confirmed"
    assert book(opt, user=BESTE)["reason"] == "not_organizer"            # not this plan's organizer
    assert book("00000000-0000-0000-0000-000000000000")["reason"] == "unknown_option"
    assert book(opt, phone=None)["missing"] == ["phone"]
    assert book(opt, time_of_day="7pm")["reason"] == "slot_full"
    assert book(opt, date="2020-01-01")["reason"] == "date_in_past"
    with session_scope() as s:
        assert s.query(Booking).count() == 0                              # nothing leaked through


def test_policy_must_be_accepted_then_booking_is_recorded(options):
    fancy = options["Fancy Place"]
    refused = book(fancy)
    assert refused["reason"] == "cancellation_policy_not_accepted" and refused["cancellation_policy"]["fee_cents"] == 2000

    done = book(fancy, accept_cancellation_policy=True)
    assert done["booked"] is True and done["confirmation_code"] and done["time"] == "18:30"

    with session_scope() as s:
        (b,) = s.scalars(select(Booking)).all()
        plan = s.get(Plan, b.plan_id)
        assert (b.status, b.provider, b.party_size, b.booking_phone_e164) == ("confirmed", "mock", 4, "+13125550101")
        assert b.confirmation_number == done["confirmation_code"] and b.external_ref and b.provider_hold_id
        assert b.cancellation_policy["fee_cents"] == 2000 and b.idempotency_key
        assert plan.status == "booked" and str(plan.selected_option_id) == fancy and plan.start_at == b.start_at

    assert book(fancy, accept_cancellation_policy=True)["reason"] == "plan_already_booked"


def test_no_policy_venue_books_without_acceptance(options, seeded):
    chat = "booking-chat-2"
    opt = {v["name"]: v["option_id"] for v in rank_venues.func(venues=[CHEAP], config=cfg(chat=chat))["ranked_venues"]}["Cheap Eats"]
    out = book_reservation.func(option_id=opt, date=DAY, time_of_day="20:00", party_size=2, confirmed=True,
                                phone="+1 (312) 555-0199", config=cfg(chat=chat))
    assert out["booked"] is True and out["cancellation_policy"] is None


def test_provider_down_is_reported_not_raised(options, monkeypatch):
    monkeypatch.setenv("BOOKING_PROVIDER_URL", "http://127.0.0.1:1")
    assert check(options["Cheap Eats"])["status"] == "timeout"
    assert book(options["Cheap Eats"])["reason"] in ("timeout", "plan_already_booked")
