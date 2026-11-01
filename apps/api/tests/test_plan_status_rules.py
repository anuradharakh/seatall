"""The plan-status blockers are pure rules over plain facts (no database, no LLM)."""

from app.agents import plan_status as ps


def _facts(**over):
    f = {
        "status": "planning", "when": "Fri Oct 16, 7:00 PM", "booking": None, "open_suggestions": 0,
        "rsvp": {"participants": 3, "accepted": 3, "declined": 0, "pending": 0, "pending_names": []},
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


def _tally(votes_by_option, eligible=2):
    options = [{"option_id": k, "name": k.title(), "votes": v} for k, v in votes_by_option.items()]
    top = max(votes_by_option.values(), default=0)
    voted = sum(votes_by_option.values())
    return {"options": options, "leading_option_ids": [k for k, v in votes_by_option.items() if top and v == top],
            "voted": voted, "eligible": eligible, "all_voted": voted == eligible}


def test_the_group_pick_is_named_so_book_it_is_never_ambiguous():
    pick = ps.group_pick(_tally({"gemini": 2, "bar": 0}))
    assert (pick["status"], pick["name"], pick["everyone"]) == ("picked", "Gemini", True)
    line = ps.pick_line(pick)
    assert "everyone has voted (2 of 2)" in line and "the group's pick is Gemini" in line and "don't ask which" in line


def test_a_tie_or_no_votes_is_said_plainly():
    tie = ps.group_pick(_tally({"gemini": 1, "bar": 1}))
    assert tie["status"] == "tie" and "tied between Gemini and Bar" in ps.pick_line(tie)
    none = ps.group_pick(_tally({"gemini": 0, "bar": 0}))
    assert none["status"] == "none" and ps.pick_line(none) == "no votes yet"
    partial = ps.group_pick(_tally({"gemini": 1, "bar": 0}, eligible=3))
    assert partial["status"] == "picked" and "1 of 3 have voted" in ps.pick_line(partial)


NO_OPTIONS = {"options": [], "voted": 0, "all_voted": False, "leading": []}


def test_next_step_people_but_no_time_is_the_calendar_check():
    # birthday traces: after resolving people the agent asked "what time?" or "what activity?" without checking calendars
    step = ps.next_step(_facts(when=None, votes=NO_OPTIONS))
    assert step == "no time yet: call check_availability before asking anyone what time suits them"


def test_next_step_when_the_organizer_just_gave_a_day_and_time_is_to_save_it():
    # test_001 traces: "let's go out this Saturday evening" from the organizer; the model checked calendars first,
    # saw "not free", and never saved it. The code knows the day and time were said, so the step says so.
    step = ps.next_step(_facts(when=None, votes=NO_OPTIONS), organizer_said="Sat Oct 24, evening")
    assert step.startswith("no time yet, and the organizer gave one in this message (Sat Oct 24, evening): save it "
                           "with set_plan_time first")
    assert ps.next_step(_facts(when=None, rsvp={"participants": 1}), organizer_said="Sat Oct 24, evening").startswith(
        "no time yet, and the organizer")                                          # even before anyone else joins
    assert "set_plan_time" not in ps.next_step(_facts(), organizer_said="Sat Oct 24, evening")    # the plan already has a time


def test_next_step_waits_for_who_is_coming():
    assert ps.next_step(_facts(when=None, rsvp={"participants": 1})) is None        # only the organizer: who's coming first


def test_next_step_an_area_and_a_time_but_no_places_is_the_search():
    # test_001 trace: "find us somewhere downtown" -> set_plan_area, "I'll look for places", and no search
    step = ps.next_step(_facts(votes=NO_OPTIONS), area="Downtown")
    assert step == "a time and an area (Downtown) but no places yet: search for places in Downtown in this reply"
    assert ps.next_step(_facts(votes=NO_OPTIONS), area="Downtown", can_search=False) is None   # at someone's home
    assert ps.next_step(_facts(votes=NO_OPTIONS)) == (                        # no area and no usual one: search Chicago
        "a time but no area chosen yet: find places across Chicago, and offer to narrow it down by area")


def test_next_step_with_no_area_uses_the_groups_usual_one_and_says_so():
    # decided 2026-10-24: never default silently to the organizer's own neighbourhood
    step = ps.next_step(_facts(votes=NO_OPTIONS), usual_area="West Loop")
    assert step.startswith("a time but no area chosen yet: find places in West Loop, where this group usually goes")
    assert ps.next_step(_facts(votes=NO_OPTIONS), usual_area="West Loop", can_search=False) is None   # at home


def test_next_step_says_nothing_once_booked():
    assert ps.next_step(_facts(when=None, status="booked")) is None


def test_next_step_once_there_are_places_says_where_the_decision_stands():
    """Batch 5: the plan block went quiet after the search and the agent improvised. The words follow the vote rule
    (Beste, 2026-10-26): one vote is enough, the organizer votes like anyone, a tie for the top is fine."""
    assert ps.next_step(_facts()).startswith("everyone has voted: Alpha is the top choice; the organizer can book it")
    some = ps.next_step(_facts(votes={"voted": 1, "all_voted": False}))
    assert some.startswith("1 of 3 have voted, top choice so far: Alpha; the organizer can book it now or wait")
    none = ps.next_step(_facts(votes={"voted": 0, "all_voted": False, "leading": []}))
    assert "no votes yet: booking needs at least one vote" in none and "the organizer too" in none
    tie = ps.next_step(_facts(votes={"leading": [{"option_id": "a", "name": "Alpha"}, {"option_id": "b", "name": "Beta"}]}))
    assert "tied for the top: Alpha and Beta; the organizer can book either" in tie
    alone = ps.next_step(_facts(votes={"voted": 0, "eligible": 1, "all_voted": False, "leading": []}))
    assert "the organizer can book whichever they like" in alone
    busy = ps.next_step(_facts(open_suggestions=1, rsvp={"pending": 1, "pending_names": ["Beste"]}))
    assert "1 suggested change waits for the organizer" in busy and "1 of 3 haven't said if they're in" in busy
    assert "Beste" not in busy                                                     # counts, never who


def test_the_vote_rule():
    tally = lambda leading, eligible=3: {"eligible": eligible, "leading_option_ids": leading,
                                         "options": [{"option_id": "a", "name": "Alpha"}, {"option_id": "b", "name": "Beta"}]}
    assert ps.vote_refusal(tally([]), "a")["reason"] == "no_votes"
    assert ps.vote_refusal(tally(["b"]), "a")["reason"] == "not_top_choice"
    assert ps.vote_refusal(tally(["a"]), "a") is None                              # one vote is enough
    assert ps.vote_refusal(tally(["a", "b"]), "b") is None                         # a tie for the top is fine
    assert ps.vote_refusal(tally([], eligible=1), "a") is None                     # planning alone: no vote needed


def test_next_step_a_new_area_after_the_places_were_found_is_a_new_search():
    # test_001 trace: places found with no area (West Loop by default), then "find us somewhere downtown" ->
    # set_plan_area only, "I'll look for places", and no search: the old places hid that a search was needed
    step = ps.next_step(_facts(), area="Downtown", found_for=["", ""])
    assert step == ("the places so far were found before an area was set; the plan's area is now Downtown: "
                    "search for places in Downtown in this reply")
    assert "found for West Loop;" in ps.next_step(_facts(), area="Downtown", found_for=["West Loop"])
    assert "search" not in ps.next_step(_facts(), area="Downtown", found_for=["downtown", "West Loop"])   # some are there
    assert "search" not in ps.next_step(_facts(), area="Downtown", found_for=[None, ""])      # an older option
    assert "search" not in ps.next_step(_facts(), area="Downtown", found_for=[""], can_search=False)
