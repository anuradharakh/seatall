"""The events ranking eval (scripts/eval_events.py) scores pairs and leaks right, on a tiny made-up snapshot (no network, no database)."""

import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import eval_events  # noqa: E402

CHI = ZoneInfo("America/Chicago")
TODAY = date(2026, 11, 16)
QUERY = {"id": "concerts", "label": "Loves concerts", "outings": ["concert_festival"]}


def _event(i, title, vector, *, days=2, free=False, category="music"):
    start = datetime(2026, 11, 16, 20, tzinfo=CHI) + timedelta(days=days)
    return {"id": f"e{i}", "title": title, "category": category, "start_at": start, "end_at": None, "all_day": False,
            "timezone": "America/Chicago", "venue_name": f"Venue {i}", "neighborhood": None, "address": None, "price_text": None,
            "is_free": free, "url": None, "summary": None, "confidence": "official", "sources": ["choose_chicago"],
            "series_key": None, "embedding": eval_events._unit(vector)}


def _snapshot():
    mood = eval_events.moods(QUERY)
    return {"taken_on": TODAY, "moods": {mood["names"]: [1.0, 0.0], mood["examples"]: [1.0, 0.0]},
            "events": [_event(1, "A real concert", [1.0, 0.1]), _event(2, "Founders meetup", [0.2, 1.0], free=True, category="social"),
                       _event(3, "Over already", [1.0, 0.0], days=-3)]}


def test_the_ranking_is_the_apps_own_search_on_the_snapshot():
    order = eval_events.ranking(_snapshot(), QUERY, "current")
    assert order == ["e1", "e2"]                                 # closest in meaning first; yesterday's event is not offered
    assert eval_events.ranking(_snapshot(), QUERY, "no_mood")[0] == "e2"     # with no mood, free wins


def test_pairs_leaks_and_the_report():
    snap = _snapshot()
    pairs = [{"pair_id": "p1", "query_id": "concerts", "type": "work_vs_fun", "winner_id": "e1", "winner_title": "A real concert",
              "loser_id": "e2", "loser_title": "Founders meetup", "note": ""}]
    results = eval_events.evaluate(snap, [QUERY], pairs, [])
    cur = results["current"]
    assert (cur["pairs"]["right"], cur["pairs"]["counted"]) == (1, 1)
    assert results["names"]["meaning"] == {"right": 1, "counted": 1}
    assert cur["leak"]["queries_leaked"] == 1                    # two events: the meetup is in the top 3 anyway
    assert results["no_mood"]["pairs"]["right"] == 0
    assert 0.3 < results["random"]["pairs"]["right"] < 0.7
    assert "pairwise" in eval_events.report(results, {"e1": "A real concert"})


def test_the_interests_ranking_pushes_down_an_event_nearest_an_outing_nobody_picked():
    """`current` is Home's search with the query's interests, each outing its own vector (snapshot["outings"])."""
    from app.registry import outings
    snap = _snapshot()
    keys = list(outings.load())
    snap["outings"] = {k: eval_events._unit([0.0, 1.0] if k == "meetup_community_event" else [1.0, 0.05 * i]) for i, k in enumerate(keys)}
    assert eval_events.ranking(snap, QUERY, "current") == ["e1", "e2"]
    meetups = {"id": "meetups", "label": "Loves meetups", "outings": ["meetup_community_event"]}
    assert eval_events.ranking(snap, meetups, "current")[0] == "e2"          # the same meetup wins for people who picked it


def test_pair_result_and_leaks():
    assert eval_events.pair_result(["a", "b"], "a", "b") is True
    assert eval_events.pair_result(["b"], "a", "b") is False     # an unlisted winner is below a listed loser
    assert eval_events.pair_result(["c"], "a", "b") is None      # neither listed: not counted
    assert eval_events.leaked(["a", "x", "b", "y"], {"y", "b"}) == ["b"]


def test_accept_keeps_flips_and_drops():
    rows = [{"pair_id": "p1", "query_id": "q", "type": "t", "winner_id": "a", "winner_title": "A", "loser_id": "b", "loser_title": "B", "note": "", "keep": "y"},
            {"pair_id": "p2", "query_id": "q", "type": "t", "winner_id": "a", "winner_title": "A", "loser_id": "c", "loser_title": "C", "note": "", "keep": "flip"},
            {"pair_id": "p3", "query_id": "q", "type": "t", "winner_id": "a", "winner_title": "A", "loser_id": "d", "loser_title": "D", "note": "", "keep": ""}]
    kept = eval_events.accept(rows)
    assert [(r["pair_id"], r["winner_id"], r["loser_id"]) for r in kept] == [("p1", "a", "b"), ("p2", "c", "a")]
    assert "keep" not in kept[0]


def test_validate_finds_bad_rows():
    pairs = [{"pair_id": "p1", "query_id": "nope", "winner_id": "a", "loser_id": "a"}, {"pair_id": "p1", "query_id": "concerts", "winner_id": "a", "loser_id": "z"}]
    problems = eval_events.validate(pairs, [{"query_id": "concerts", "event_id": "zz"}], [QUERY], {"a"})
    assert len(problems) == 5


def test_the_query_file_is_valid():
    from app.registry import outings
    queries = eval_events.load_queries()
    assert len({q["id"] for q in queries}) == len(queries)
    assert all(outings.lookup(k) for q in queries for k in q["outings"])
