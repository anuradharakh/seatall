# Scenario tests for group / people resolution and plan building.
# Every scenario lives in tests/fixtures/mock_groups.py so the demo script and the tests
# use the same cases. Run:  cd apps/api && python -m pytest -q

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.fixtures.mock_users import USERS, GUESTS, GROUPS, MOCK_GROUPS, MOCK_SCENARIOS, active_member_ids  # noqa: E402
from tests.fixtures.mock_groups import GROUP_SCENARIOS, PLAN_SCENARIOS, PEOPLE_SCENARIOS, GROUP_CHATS  # noqa: E402
from app.services.resolution import resolve_group, resolve_people, build_plan_profile, group_for_chat  # noqa: E402

pytestmark = pytest.mark.usefixtures("mock_directory")


# ── Data integrity ───────────────────────────────────────────────────────────

def test_ids_unique_and_references_valid():
    ids = list(USERS) + list(GUESTS)
    assert len(ids) == len(set(ids))
    for g in GROUPS.values():
        member_ids = [m["user_id"] for m in g["members"]]
        assert len(member_ids) == len(set(member_ids)), g["group_id"]
        assert g["owner_id"] in member_ids, g["group_id"]
        assert all(m in USERS or m in GUESTS for m in member_ids), g["group_id"]
        assert {m["role"] for m in g["members"]} <= {"owner", "admin", "member"}
        assert {m["status"] for m in g["members"]} <= {"active", "invited", "left"}
        assert g["type"] in {"friends", "recurring", "one_off"}
        assert (g["type"] == "recurring") == bool(g["recurring"]), g["group_id"]
    for chat_id, msgs in GROUP_CHATS.items():
        g = group_for_chat(chat_id)
        assert g, chat_id
        assert all(m["sender_id"] in active_member_ids(g) for m in msgs), chat_id


def test_handles_unique():
    handles = [u["handle"] for u in USERS.values()]
    assert len(handles) == len(set(handles))


def test_person_scenarios_reference_real_groups():
    for s in MOCK_SCENARIOS:
        assert s["group"] is None or s["group"] in MOCK_GROUPS, s["id"]


# ── Group resolution ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("s", GROUP_SCENARIOS, ids=[s["id"] for s in GROUP_SCENARIOS])
def test_group_scenario(s):
    r = resolve_group(s["user"], s["text"])
    exp = s["expect"]
    assert r["status"] == exp["status"], (s["why"], r)
    if "group_id" in exp:
        assert r["group"]["group_id"] == exp["group_id"], s["why"]
    if "options" in exp:
        assert [o["group_id"] for o in r["options"]] == exp["options"], s["why"]
    if "archived" in exp:
        assert r["archived"] is exp["archived"]
    if r["status"] in ("ambiguous", "unsure", "not_found"):
        assert r["question"]


def test_not_found_lists_only_own_groups():
    r = resolve_group("user_001", "dinner with the wine group")
    ids = {g["group_id"] for g in r["your_groups"]}
    assert "wine_thursday" not in ids and "book_club" in ids


# ── People resolution ────────────────────────────────────────────────────────

@pytest.mark.parametrize("s", PEOPLE_SCENARIOS, ids=[s["id"] for s in PEOPLE_SCENARIOS])
def test_people_scenario(s):
    heard = re.findall(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)?\b", s["text"])
    r = resolve_people(s["user"], s["text"], names=heard)
    exp = s["expect"]
    if "matched" in exp:
        assert r["matched"] == exp["matched"], (s["why"], r)
    if "ambiguous" in exp:
        got = {k: [o["user_id"] for o in v] for k, v in r["ambiguous"].items()}
        assert got == exp["ambiguous"], s["why"]
    if "unknown" in exp:
        assert r["unknown"] == exp["unknown"], (s["why"], r)


# ── Plan building ────────────────────────────────────────────────────────────

def _plan(s):
    g = GROUPS[s["group_id"]]
    members = active_member_ids(g)
    guests = [m["user_id"] for m in g["members"] if m["status"] == "active" and m["user_id"] in GUESTS]
    pending = [m["user_id"] for m in g["members"] if m["status"] == "invited"]
    return build_plan_profile(s["user"], members, guests, group=g, pending_ids=pending)


@pytest.mark.parametrize("s", PLAN_SCENARIOS, ids=[s["id"] for s in PLAN_SCENARIOS])
def test_plan_scenario(s):
    p = _plan(s)
    exp = s["expect"]
    ids = lambda xs: sorted(x["user_id"] for x in xs)  # noqa: E731
    if "members" in exp:
        assert ids(m for m in p["members"] if m["kind"] == "member") == exp["members"], s["why"]
    if "guests" in exp:
        assert ids(m for m in p["members"] if m["kind"] == "guest") == exp["guests"]
    if "pending" in exp:
        assert ids(p["pending_members"]) == exp["pending"]
    if "budget_tier" in exp:
        assert p["budget"]["tier"] == exp["budget_tier"], (s["why"], p["budget"])
    if "budget_source" in exp:
        assert p["budget"]["source"] == exp["budget_source"]
    if "budget_conflict" in exp:
        assert p["budget"]["conflict"] is exp["budget_conflict"]
    if "home_area" in exp:
        assert p["location"]["area"] == exp["home_area"]
    if "confirm_inferred_group_norms" in exp:
        assert p["group_norms_inferred"] is exp["confirm_inferred_group_norms"]
    if "ask_dietary_once" in exp:
        assert ids(p["data_gaps"]["ask_dietary_once"]) == exp["ask_dietary_once"], s["why"]
    if "do_not_ask" in exp:
        assert ids(p["data_gaps"]["do_not_ask"]) == exp["do_not_ask"]
    if "confirm_inferred" in exp:
        assert ids(p["data_gaps"]["confirm_inferred"]) == exp["confirm_inferred"]
    if "no_time_info" in exp:
        assert ids(p["scheduling"]["no_time_info"]) == exp["no_time_info"]
    if "dietary" in exp:
        assert p["dietary_must_accommodate"] == exp["dietary"]
    if "display_names" in exp:
        names = {m["user_id"]: m["name"] for m in p["members"]}
        for uid, label in exp["display_names"].items():
            assert names[uid] == label


def test_unknown_budget_defaults_to_two():
    p = build_plan_profile("user_011", ["user_011", "user_005"])
    assert p["budget"] == {"tier": 2, "source": "default", "min": None, "max": None, "conflict": False}
    assert p["location"]["area"] == "the Loop"


def test_a_budget_set_on_the_plan_wins_over_profiles_and_the_default():
    p = build_plan_profile("user_011", ["user_011", "user_005"], plan_budget=1)
    assert p["budget"]["tier"] == 1 and p["budget"]["source"] == "plan"
    assert build_plan_profile("user_002", ["user_002", "user_005"])["budget"]["tier"] == 3     # user_002's profile: $$$
    overridden = build_plan_profile("user_002", ["user_002", "user_005"], plan_budget=1)      # "cheaper" for this outing
    assert overridden["budget"]["tier"] == 1 and overridden["budget"]["source"] == "plan"
    assert (overridden["budget"]["min"], overridden["budget"]["max"]) == (3, 3)                # profiles kept for context


def test_non_food_outing_never_asks_dietary():
    p = build_plan_profile("user_002", ["user_002", "user_005"], food=False)
    assert p["data_gaps"]["ask_dietary_once"] == []
