"""Privacy fix: what the agent learns about people's dietary needs is combined, with no names attached, in a private
chat too (the A/B found SeatAll saying "Anu's gluten-free needs" to the organizer, by inference). No LLM.

Run with local Postgres up:  make test-db
"""

from app.agents import tools
from scripts.seed import sid

BESTE = str(sid("user", "beste"))      # no restrictions; Anu is gluten-free, Minhae vegan (seed personas)
DIETS = {"gluten_free", "vegan", "vegetarian", "halal", "kosher", "pescatarian"}


def _named_records(value, path=""):
    """Every dict in the output that names a person, with where it is."""
    if isinstance(value, dict):
        if "name" in value:
            yield path, value
        for k, v in value.items():
            yield from _named_records(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _named_records(v, f"{path}[{i}]")


def _mentions_a_diet(record: dict) -> bool:
    text = " ".join(str(v).lower() for k, v in record.items() if k not in ("user_id",))
    return any(d in text or d.replace("_", "-") in text or d.replace("_", " ") in text for d in DIETS)


def test_a_private_plan_for_friends_gets_combined_needs_and_no_names_next_to_them(seeded):
    out = tools.resolve_participants.func(person_names=["Anu", "Minhae"], food_outing=True, config={"configurable": {
        "user_id": BESTE, "thread_id": "privacy-1", "chat_id": "privacy-1", "shared": False}})
    assert {"gluten_free", "vegan"} <= set(out["dietary_must_accommodate"])          # the constraint is there...
    leaks = [path for path, rec in _named_records(out) if _mentions_a_diet(rec)]
    assert leaks == [], f"a person is paired with a dietary need at {leaks}"         # ...but never whose it is
    assert "never say which person has which" in out["privacy"]
