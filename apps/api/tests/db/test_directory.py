"""S5 gate: the agent's people/group records come from Postgres and keep the scenario behaviour.

Run with local Postgres up:  make test-db   (uses seatall_test, seeded by the conftest fixture)
"""

import pytest
from sqlalchemy import text

from app.data.directory import GROUPS, MOCK_GROUPS, MOCK_USERS, USERS, active_member_ids
from app.services.resolution import build_plan_profile, resolve_group, resolve_people


@pytest.fixture(scope="module")
def ids(seeded):
    users = {u["handle"]: uid for uid, u in USERS.items()}
    groups = {g["name"]: gid for gid, g in GROUPS.items()}
    return users, groups


def test_people_keep_tri_state_and_sources(ids):
    u, _ = ids
    assert len(USERS) == 12
    anu = USERS[u["anu"]]
    assert anu["name"] == "Anu" and anu["last_name"] is None
    assert anu["preferences"]["dietary"] == ["gluten_free"] and anu["preferences"]["budget_tier"] is None
    assert anu["meta"]["declined"] == ["budget_tier"]
    assert USERS[u["samchen"]]["last_name"] == "Chen"
    assert USERS[u["sam"]]["preferences"]["dietary"] is None             # never answered
    assert "vibe" in USERS[u["tom"]]["meta"]["declined"]                 # column vibes -> key vibe
    diego = USERS[u["diego"]]["meta"]
    assert set(diego["source"].values()) == {"inferred"} and diego["updated_at"] == "2026-02-01"


def test_mock_calendars_and_legacy_shape(ids):
    u, _ = ids
    assert USERS[u["minhae"]]["mock_calendar"] == {"connected": False, "weekly_busy": []}
    assert MOCK_USERS[u["alberto"]]["calendar"]["mock_busy_slots"] == ["Friday 6 PM - 7 PM"]
    assert MOCK_USERS[u["anu"]]["preferences"]["budget_per_person"] is None


def test_friends_are_added_plus_shared_groups(ids):
    u, _ = ids
    assert USERS[u["tom"]]["friend_ids"] == [u["alberto"]]
    assert {u["sam"], u["samchen"]} <= set(USERS[u["beste"]]["friend_ids"])
    assert u["diego"] not in USERS[u["alberto"]]["friend_ids"]


def test_groups_shape(seeded, ids):
    eng, _, _ = seeded
    u, g = ids
    wine = GROUPS[g["Wine Thursday 🍷"]]
    assert wine["type"] == "recurring" and "wine night" in wine["aliases"]
    assert wine["owner_id"] == u["anu"]
    assert "source" not in wine["norms"] and wine["meta"]["source"] == {"norms": "inferred"}
    assert {m["user_id"]: m["status"] for m in wine["members"]}[u["jordan"]] == "invited"
    with eng.connect() as conn:
        chat = conn.execute(text("SELECT id FROM conversations WHERE kind = 'group' AND group_id = :g"),
                            {"g": wine["group_id"]}).scalar_one()
    assert wine["chat_id"] == str(chat)
    assert g["Maya's Farewell"] not in MOCK_GROUPS                      # archived groups left out


def test_resolution_runs_on_database_records(ids):
    u, g = ids
    wine_id = g["Wine Thursday 🍷"]
    assert resolve_group(u["anu"], "wine night again?")["group"]["group_id"] == wine_id
    r = resolve_group(u["anu"], "dinner with my thursday group")
    assert r["status"] == "ambiguous" and len(r["options"]) == 2
    assert len(resolve_people(u["beste"], "dinner with Sam")["ambiguous"]["sam"]) == 2
    assert resolve_people(u["alberto"], "dinner with Diego", names=["Diego"])["unknown"] == ["Diego"]

    wine = GROUPS[wine_id]
    p = build_plan_profile(u["anu"], active_member_ids(wine), group=wine, pending_ids=[u["jordan"]])
    assert {m["user_id"] for m in p["members"]} == {u["anu"], u["beste"], u["maya"]}
    assert p["budget"]["tier"] == 3 and p["location"] == {"area": "West Loop", "source": "group_norm"}
    assert p["group_norms_inferred"] is True
    assert [x["user_id"] for x in p["pending_members"]] == [u["jordan"]]
