# End-to-end checks of the resolve_participants agent tool (no LLM needed).
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app.agents.tools import resolve_participants  # noqa: E402

pytestmark = pytest.mark.usefixtures("mock_directory")


@pytest.fixture(autouse=True)
def in_memory_guest_store(monkeypatch):
    """These scenarios use fixture users (ids like user_001), which are not database rows, so the
    chat-described-people store is replaced by a dict. The Postgres-backed store is tested in
    tests/db/test_chat_guests.py."""
    from app.memory import chat_guests
    people = {}

    def save(thread_id, speaker_id, guests, plan_id=None, on_plan=None):
        for g in guests:
            key = (thread_id, g["name"].strip().lower())
            people[key] = {**people.get(key, {"name": g["name"], "prefs": {}}), "prefs": chat_guests._merge(people.get(key, {}).get("prefs", {}), g)}

    def records(thread_id, names=None, plan_id=None):
        wanted = None if names is None else {n.strip().lower() for n in names}
        return [{"name": v["name"], "cuisines": v["prefs"].get("cuisines_like", []), "dietary": v["prefs"].get("dietary", []),
                 "avoid": v["prefs"].get("cuisines_dislike", []), "budget_per_person": v["prefs"].get("budget_per_person")}
                for (t, k), v in people.items() if t == thread_id and (wanted is None or k in wanted)]

    monkeypatch.setattr(chat_guests, "save", save)
    monkeypatch.setattr(chat_guests, "records", records)

_call = resolve_participants.func


def run(user_id, chat_id="test_chat", **kw):
    return _call(config={"configurable": {"user_id": user_id, "thread_id": chat_id}}, **kw)


def test_ambiguous_group_asks_then_resolves_by_id():
    r = run("user_004", people_text="my thursday group")
    assert r["status"] == "needs_clarification" and r["clarify"]["about"] == "group"
    r = run("user_004", group_id="wine_thursday")
    assert r["member_ids"] == ["user_004", "user_002", "user_009"]
    assert [p["user_id"] for p in r["pending_members"]] == ["user_010"]
    assert r["member_count"] == 3


def test_two_sams_ask_then_resolve_by_id():
    r = run("user_002", people_text="Sam", person_names=["Sam"])
    assert r["clarify"]["about"] == "person"
    assert {o["user_id"] for o in r["clarify"]["options"]} == {"user_005", "user_006"}
    r = run("user_002", people_text="Sam", person_names=["Sam"], member_ids=["user_006"])
    assert r["member_ids"] == ["user_002", "user_006"]


def test_exclusion():
    r = run("user_002", people_text="the team", exclude_names=["Anu"])
    assert r["group_id"] == "seatall_team" and "user_004" not in r["member_ids"]


def test_cannot_inject_strangers_or_foreign_groups():
    assert run("user_001", member_ids=["user_008"])["member_ids"] == ["user_001"]
    assert run("user_001", group_id="wine_thursday")["status"] == "error"


def test_group_chat_defaults_to_its_group():
    r = run("user_009", chat_id="chat_wine_thursday", people_text="")
    assert r["group_id"] == "wine_thursday"


def test_stranger_sharing_a_members_name_is_a_guest():
    r = run("user_001", chat_id="jordan_chat", people_text="Jordan", person_names=["Jordan"],
            guest_preferences=[{"name": "Jordan", "dietary": ["vegan"]}], food_outing=True)       # a meal (4b)
    assert "vegan" in r["dietary_must_accommodate"]
    assert r["unknown_participants"] == []
    assert "user_010" not in r["member_ids"]  # Jordan Lee is not Alberto's friend


def test_everyone_left_is_solo_and_archived_is_flagged():
    assert run("user_007", people_text="old roommates")["status"] == "solo"
    assert run("user_002", people_text="Maya's farewell")["group_note"]


def test_declined_member_never_asked_and_non_food_skips_dietary():
    r = run("user_001", people_text="book club", food_outing=False)
    # the model gets the topics, never who declined them (it read out "Anu has a specific budget ...")
    assert "do_not_ask" not in r["data_gaps"] and "budget" in r["data_gaps"]["do_not_ask_about"]
    assert "user_011" not in json.dumps(r["data_gaps"]) and r["data_gaps"]["ask_dietary_once"] == []


def test_empty_assistant_messages_never_go_back_to_the_model():
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from app.agents.orchestrator import clean_history

    history = [
        HumanMessage("hi"),
        AIMessage("", tool_calls=[{"name": "remember_preference", "args": {}, "id": "1"}]),   # a tool call: kept
        ToolMessage("{}", tool_call_id="1"),
        AIMessage(""),                                                                          # empty reply: dropped
        AIMessage([{"type": "text", "text": "  "}]),                                            # blank parts: dropped
        AIMessage([{"type": "text", "text": "Got it"}]),
        HumanMessage("next"),
    ]
    kept = clean_history(history)
    assert [type(m).__name__ for m in kept] == ["HumanMessage", "AIMessage", "ToolMessage", "AIMessage", "HumanMessage"]
    assert kept[1].tool_calls and kept[3].content[0]["text"] == "Got it"
