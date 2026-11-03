"""A1: the agent hears what people love doing (onboarding's activity_interests) while no outing is named, counted
and never who, plus what the group usually does; a named outing gets no ideas line (a fake Jev; no LLM).

Run with local Postgres up:  make test-db
"""

import pytest

from app.agents import routing
from app.services.resolution import build_plan_profile, rank_activities
from scripts.seed import sid

from tests.db.test_routing import FakeJev

TEAM_CHAT = str(sid("group-chat", "seatall_team"))    # Beste, Alberto, Minhae, Anu: interests in the seed
BESTE, TOM = str(sid("user", "beste")), str(sid("user", "tom"))


@pytest.fixture
def jev(seeded, monkeypatch):
    monkeypatch.setenv("SEATALL_ROUTING", "on")
    monkeypatch.setattr(routing, "_jev", lambda: FakeJev())


def test_activities_are_ranked_by_how_many_people_love_them():
    ranked = rank_activities([["bar", "karaoke", "bar"], ["karaoke"], None, [], ["not_on_the_sheet"]])
    assert ranked == [{"key": "karaoke", "name": "Karaoke", "people": 2}, {"key": "bar", "name": "Bar", "people": 1}]


def test_the_plan_profile_counts_interests_without_names(seeded):
    from app.data import directory
    directory.refresh()
    team = [str(sid("user", h)) for h in ("beste", "alberto", "minhae", "anu")]
    loved = build_plan_profile(BESTE, team)["activities_loved"]
    assert {"key": "activity_venue", "name": "Activity Venue", "people": 3} in loved
    assert all(set(a) == {"key", "name", "people"} for a in loved)


def test_no_outing_named_gets_the_groups_ideas(jev):
    line = routing.for_run(TEAM_CHAT, None, BESTE, "let's do something friday")["line"]
    ideas = next(x for x in line.split("\n- ") if x.startswith("Ideas"))
    assert "Activity Venue (e.g. bowling" in ideas and "3 of 4" in ideas
    assert "never say who loves what" in ideas
    assert not any(n in ideas for n in ("Beste", "Alberto", "Minhae", "Anu"))


def test_a_named_outing_or_a_night_at_home_gets_no_ideas(jev):
    assert "Ideas" not in ((routing.for_run(TEAM_CHAT, None, BESTE, "brunch sunday?") or {}).get("line") or "")
    assert "Ideas" not in ((routing.for_run(TEAM_CHAT, None, BESTE, "something friday at mine") or {}).get("line") or "")


def test_someone_with_no_interests_and_no_group_gets_no_ideas(jev):
    line = (routing.for_run("chat_tom_alone", None, TOM, "let's do something friday") or {}).get("line") or ""
    assert line.startswith("Outing: unclear") and "Ideas" not in line
