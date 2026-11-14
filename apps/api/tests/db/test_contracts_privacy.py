"""Design contract, rule 4 (docs/AGENT_DESIGN.md "The six design rules"): genuinely private profile data never reaches the model, whatever
tool returns it. What everyone already sees in the app (who is in the plan, who hasn't answered) is fine. No LLM.

Run with local Postgres up:  make test-db
"""

import pytest

from app.agents import tools
from app.persistence.plans import record_participants
from scripts.seed import sid

BESTE, ANU, MINHAE = (str(sid("user", h)) for h in ("beste", "anu", "minhae"))
PRIVATE_KEYS = {"home_area", "max_travel_minutes", "transport", "travel", "preferred_times"}


def cfg(chat):
    return {"configurable": {"user_id": BESTE, "thread_id": chat, "chat_id": chat, "user_timezone": "America/Chicago",
                             "run": {"user_message": "dinner friday with anu and minhae"}}}


def _private(value, path="result"):
    """Every place a private key appears, anywhere in a nested result."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k in PRIVATE_KEYS:
                yield f"{path}.{k}"
            yield from _private(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _private(v, f"{path}[{i}]")


def test_resolving_people_sends_no_private_profile_data(seeded):
    out = tools.resolve_participants.func(person_names=["Anu", "Minhae"], food_outing=True, config=cfg("priv-1"))
    assert list(_private(out)) == []


def test_checking_calendars_sends_no_private_profile_data(seeded):
    record_participants("priv-2", BESTE, None, [BESTE, ANU, MINHAE])
    out = tools.check_availability.func(member_ids=[BESTE, ANU, MINHAE], config=cfg("priv-2"))
    assert list(_private(out)) == []


def test_in_a_two_person_plan_the_budget_range_isnt_given_away(seeded):
    out = tools.resolve_participants.func(person_names=["Minhae"], food_outing=True, config=cfg("priv-3"))
    assert out["member_count"] == 2 and "min" not in out["budget"] and "max" not in out["budget"]
    assert all(c["description"] == "Budgets differ." for c in out["conflicts"] if c["type"] == "budget")
