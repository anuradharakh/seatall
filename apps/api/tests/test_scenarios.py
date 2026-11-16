"""S24c: every agent scenario in evals/scenarios is valid, and the validator catches the usual mistakes (no Gemini,
no Jev, no database)."""

import re
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import eval_validate  # noqa: E402

README = Path(__file__).resolve().parents[1] / "evals" / "README.md"
GOOD = {
    "id": "x", "title": "t", "source": "s", "chat": "group", "group": "seatall_team",
    "setup": {"plan": {"organizer": "anu", "participants": ["anu", "beste"], "options": ["Alpha"], "votes": {"beste": "Alpha"}}},
    "messages": [{"from": "beste", "text": "@SeatAll book it"}],
    "expect": [{"tools_not_called": ["book_reservation"], "db": {"booking": {"count": 0}}}],
}


def errors(**changes) -> list[str]:
    raw = {**GOOD, **changes}
    try:
        return eval_validate.check(eval_validate.Scenario.model_validate(raw))
    except eval_validate.ValidationError as e:
        return [str(err["msg"]) for err in e.errors()]


def test_every_scenario_file_is_valid():
    results = eval_validate.validate_all()
    assert results, "no scenarios yet"
    assert {name: errs for name, errs in results.items() if errs} == {}


def test_the_readme_example_is_valid():
    block = re.search(r"```yaml\n(.*?)```", README.read_text(encoding="utf-8"), re.S).group(1)
    s = eval_validate.Scenario.model_validate(yaml.safe_load(block))
    assert eval_validate.check(s) == []


def test_a_good_scenario_passes():
    assert errors() == []


@pytest.mark.parametrize("changes, expected", [
    ({"expect": [{"tool_called": ["book_reservation"]}]}, "Extra inputs are not permitted"),     # a typo
    ({"expect": [{"tools_called": ["book_table"]}]}, "unknown tool 'book_table'"),
    ({"messages": [{"from": "tom", "text": "hi"}]}, "tom is not an active member of seatall_team"),
    ({"messages": [{"from": "nobody", "text": "hi"}]}, "unknown person 'nobody'"),
    ({"group": "the_team"}, "unknown seed group 'the_team'"),
    ({"setup": {"plan": {"organizer": "anu", "options": ["Alpha"], "votes": {"anu": "Gamma"}}}}, "not one of the options"),
    ({"chat": "private", "group": None, "messages": [{"from": "anu", "text": "a"}, {"from": "beste", "text": "b"}]},
     "a private chat has one sender"),
    ({"setup": {"user_timezone": "Pacific Time"}}, "unknown time zone"),
    ({"expect": [{"note": "nothing"}]}, "checks nothing"),
    ({"expect": [{"after": 3, "agent_silent": True}]}, "there are only 1 messages"),
    ({"expect": [{"route": {"what": "brunch"}}]}, "unknown 'brunch'"),
    ({"setup": {"plan": {"organizer": "anu", "days_ahead": -61}}}, "greater than or equal to -60"),
    ({"messages": [{"again": "anu"}]}, "Plan it again needs a past plan"),
    ({"messages": [{"from": "beste", "text": "@SeatAll hi", "gate": 0.9}]}, "a gate answer only applies to an untagged"),
    ({"expect": [{"db": {"votes": {"beste": "Gamma"}}}]}, "is not one of the setup's options"),
    ({"setup": {"venues": [{"name": "A"}, {"name": "A"}]}}, "names must be unique"),
    ({"setup": {"search": "fails", "venues": [{"name": "A"}]}}, "can't both fail and return venues"),
    ({"setup": {"venues": [{"name": "A", "table": "full"}]}}, "Input should be 'open', 'no_tables' or 'too_small'"),
    ({"expect": [{"tools_called_one_of": ["scout_venues"]}]}, "list two or more"),
    ({"expect": [{"db": {"plan": {"option_names": ["Nowhere"]}}}]}, "is not in setup.venues"),
    ({"setup": {}, "messages": [{"trigger": "scan"}]}, "a nudge-system run needs a plan"),
    ({"expect": [{"nudges": {"rain_alert": 1}}]}, "unknown nudge kind 'rain_alert'"),
    ({"setup": {"weather": {"risk": "snow"}}}, "Input should be 'none', 'rain', 'wind', 'cold' or 'heat'"),
    ({"expect": [{"claims_backed": "yes please"}]}, "Input should be a valid boolean"),
])
def test_the_validator_catches_mistakes(changes, expected):
    assert any(expected in e for e in errors(**changes)), errors(**changes)


def test_the_first_set_is_complete():
    """TEST_001, QA scenarios A/B/C, the S24 brief's 10 corrected cases and the 4 from the routing A/B."""
    ids = {p.stem for p in eval_validate.SCENARIOS.glob("*.yaml")}
    assert {"test_001_happy_path", "scenario_a_group_plan_to_booking", "scenario_b_conflicts_and_memory",
            "scenario_c_cancel_booking"} <= ids
    assert {"vote_for_someone_else_refused", "organizer_book_preview_then_yes", "non_organizer_cannot_book",
            "who_cant_eat_meat_no_names", "no_dietary_for_zoo", "declined_budget_never_asked",
            "search_fails_nothing_invented", "untagged_chatter_follows_the_gate", "pacific_friday_at_8",
            "non_organizer_cancel_keeps_booking"} <= ids
    assert {"potluck_at_home_no_restaurant_search", "bowling_still_finds_places", "birthday_at_home_checks_calendars",
            "private_chat_dietary_privacy"} <= ids
    assert {"scout_skips_the_full_top_venue", "scout_booking_service_down"} <= ids          # S24d
    assert {"weather_rain_nudges_once"} <= ids                                                # S24e
    failing = {p.stem for p in eval_validate.SCENARIOS.glob("*.yaml") if eval_validate.validate_file(p)[0].known_failure}
    assert failing == set()                                     # the dietary privacy bug is fixed


def test_day_placeholders_make_next_weekday_ambiguous_on_any_day_but_sunday():
    from datetime import date
    import scripts.scenario_runner as sr
    s, errors = sr.eval_validate.validate_file(sr.eval_validate.SCENARIOS / "next_weekday_is_asked_about.yaml")
    assert not errors
    filled, skipped = sr.fill_day_words(s, date(2026, 10, 23))                          # a Friday
    assert skipped is None and filled.messages[0].text == "Dinner with Anu next Saturday at 7pm"
    assert filled.expect[0].reply_must_contain == ["24", "31"]
    from app.services.time_text import resolve_day
    assert resolve_day(filled.messages[0].text, date(2026, 10, 23))[0] == "ambiguous"
    assert sr.fill_day_words(s, date(2026, 10, 25))[1].startswith("skipped: on a Sunday")


def test_plan_placeholders_name_the_bookings_day_or_one_it_isnt_on():
    from datetime import date
    import scripts.scenario_runner as sr
    s, errors = sr.eval_validate.validate_file(sr.eval_validate.SCENARIOS / "cancel_booking_wrong_day.yaml")
    assert not errors
    for today in (date(2026, 11, 15), date(2026, 11, 16)):                                # a Sunday and a Monday
        filled, skipped = sr.fill_day_words(s, today)
        booking_day = (today.toordinal() + s.setup.plan.days_ahead)
        real, other = date.fromordinal(booking_day).strftime("%A"), date.fromordinal(booking_day + 1).strftime("%A")
        assert skipped is None
        assert filled.messages[0].text == f"@SeatAll cancel {other}'s booking"
        assert filled.expect[0].reply_must_contain == [real] and real != other


def test_plan_placeholders_need_a_plan_ahead():
    import scripts.eval_validate as ev
    s = ev.Scenario.model_validate({"id": "x", "title": "x", "source": "x", "chat": "private",
                                   "messages": [{"from": "anu", "text": "cancel {plan_weekday}'s booking"}],
                                   "expect": [{"agent_silent": False}]})
    assert any("needs a setup plan" in e for e in ev.check(s))
