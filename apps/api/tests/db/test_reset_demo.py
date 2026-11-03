"""`make seed` gives a new teammate every person and the 4 demo groups; `make reset-demo` goes back to that."""

import pytest
from sqlalchemy import func, select

from app.agents.tools import rank_venues
from app.db.models import Conversation, Group, GroupMember, Message, Plan, User
from app.db.session import session_scope
from app.persistence.plans import record_participants
from scripts import reset_demo
from scripts.seed import load_emails, seed, sid
from seed.data import DEMO_GROUPS

DEMO = {
    "Wine Thursday 🍷": {"anu", "beste", "minhae"},
    "SeatAll Team": {"anu", "alberto", "beste", "minhae"},
    "Veg Friends": {"anu", "alberto", "minhae"},
    "Booking UI Test": {"anu", "minhae"},
}


def groups_now() -> dict[str, set[str]]:
    with session_scope() as s:
        rows = s.execute(select(Group.name, User.handle).join(GroupMember, GroupMember.group_id == Group.id)
                         .join(User, User.id == GroupMember.user_id).where(GroupMember.status == "active"))
        out: dict[str, set[str]] = {}
        for name, handle in rows:
            out.setdefault(name, set()).add(handle)
        return out


def count(model):
    with session_scope() as s:
        return s.scalar(select(func.count()).select_from(model))


def test_the_demo_seed_has_everyone_and_exactly_the_four_groups(seeded):
    seed(load_emails(), DEMO_GROUPS)
    # `seeded` loaded the 17 scenario groups; reset to the demo set removes the rest.
    reset_demo.reset_booking_provider = lambda: "skipped in tests"
    assert reset_demo.main() == 0
    assert groups_now() == DEMO
    assert count(User) == 12
    with session_scope() as s:
        admins = dict(s.execute(select(Group.name, User.handle).join(User, User.id == Group.created_by)).all())
    assert admins["Wine Thursday 🍷"] == "anu" and admins["Booking UI Test"] == "anu"


def test_reset_removes_plans_and_chats_but_keeps_people_and_is_repeatable(seeded):
    record_participants("reset-chat", str(sid("user", "anu")), None, [str(sid("user", "anu")), str(sid("user", "minhae"))])
    rank_venues.func(venues=[{"place_id": "rs-1", "name": "Reset Cafe", "address": "1 A St"}],
                     config={"configurable": {"user_id": str(sid("user", "anu")), "thread_id": "reset-chat"}})
    assert count(Plan) >= 1
    reset_demo.reset_booking_provider = lambda: "skipped in tests"

    assert reset_demo.main() == 0
    # only the demo groups' past outings come back (done plans, so their rhythm shows: readiness plan C7)
    from seed.data import DEMO_GROUPS as GROUPS_SEEDED
    past = sum(len(g.get("past_outings", [])) for g in GROUPS_SEEDED)
    with session_scope() as s:
        statuses = set(s.scalars(select(Plan.status)))
    assert count(Plan) == past and statuses == {"completed"} and count(Message) == 0
    assert count(User) == 12 and groups_now() == DEMO
    with session_scope() as s:
        kinds = dict(s.execute(select(Conversation.kind, func.count()).group_by(Conversation.kind)).all())
    assert kinds == {"assistant": 12, "group": 4}

    assert reset_demo.main() == 0                                  # nothing to remove the second time
    assert groups_now() == DEMO
