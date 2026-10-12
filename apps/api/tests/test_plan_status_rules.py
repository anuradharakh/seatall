"""The plan-status blockers are pure rules over plain facts (no database, no LLM)."""

from app.agents import plan_status as ps


def _facts(**over):
    f = {
        "status": "planning", "when": "Fri Oct 16, 7:00 PM", "booking": None, "open_suggestions": 0,
        "rsvp": {"invited": 3, "accepted": 3, "declined": 0, "pending": 0, "pending_names": []},
        "votes": {"options": [{"option_id": "a", "name": "Alpha", "votes": 2}, {"option_id": "b", "name": "Beta", "votes": 1}],
                  "voted": 3, "eligible": 3, "all_voted": True, "not_voted_names": [],
                  "leading": [{"option_id": "a", "name": "Alpha"}]},
    }
    for key, value in over.items():
        f[key] = {**f[key], **value} if isinstance(value, dict) and isinstance(f.get(key), dict) else value
    return f


def test_a_settled_plan_has_no_blockers():
    assert ps.blockers(_facts()) == []


def test_each_open_item_is_its_own_blocker():
    assert ps.blockers(_facts(votes={"options": [], "all_voted": False, "leading": []})) == [ps.NO_OPTIONS]
    assert ps.blockers(_facts(when=None)) == [ps.NO_TIME]
    assert ps.blockers(_facts(rsvp={"pending": 1, "pending_names": ["Beste"]})) == [ps.PENDING_RSVPS]
    assert ps.blockers(_facts(votes={"voted": 2, "all_voted": False})) == [ps.VOTES_MISSING]
    assert ps.blockers(_facts(votes={"leading": [{"option_id": "a"}, {"option_id": "b"}]})) == [ps.VOTE_TIE]
    assert ps.blockers(_facts(open_suggestions=2)) == [ps.OPEN_SUGGESTIONS]


def test_no_votes_counted_as_missing_when_there_is_nothing_to_vote_on():
    out = ps.blockers(_facts(when=None, votes={"options": [], "voted": 0, "all_voted": False, "leading": []}))
    assert out == [ps.NO_OPTIONS, ps.NO_TIME]


def test_booked_or_closed_plans_have_nothing_in_the_way():
    stuck = {"when": None, "rsvp": {"pending": 2}}
    assert ps.blockers(_facts(status="booked", **stuck)) == []
    assert ps.blockers(_facts(status="cancelled", **stuck)) == []
    assert ps.blockers(_facts(booking={"status": "held", "venue": "Alpha"}, **stuck)) == []
