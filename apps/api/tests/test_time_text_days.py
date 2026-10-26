"""Day words become dates in code (no database, no LLM). The model used to do this arithmetic and "next Friday" came
out Oct 23 in one run and Oct 30 in another. Decided 2026-10-19: "next <weekday>" while that weekday is still ahead
this week is ambiguous, and SeatAll asks once."""

from datetime import date

import pytest

from app.services.time_text import resolve_day

MON, FRI, SAT = date(2026, 10, 19), date(2026, 10, 23), date(2026, 10, 24)


@pytest.mark.parametrize("said, today, day", [
    ("friday", MON, date(2026, 10, 23)), ("this Friday", MON, date(2026, 10, 23)), ("fri", MON, date(2026, 10, 23)),
    ("dinner friday at 8", MON, date(2026, 10, 23)), ("friday", FRI, FRI),                      # said on Friday: today
    ("next friday", SAT, date(2026, 10, 30)), ("next friday", FRI, date(2026, 10, 30)),       # the weekday has passed
    ("next monday", MON, date(2026, 10, 26)),
    ("tomorrow", MON, date(2026, 10, 20)), ("tonight", MON, MON), ("day after tomorrow", MON, date(2026, 10, 21)),
    ("the 24th", MON, date(2026, 10, 24)), ("the 5th", MON, date(2026, 11, 5)),             # next month once past
    ("Oct 30", MON, date(2026, 10, 30)), ("30 october", MON, date(2026, 10, 30)), ("10/24", MON, date(2026, 10, 24)),
    ("friday the 30th", MON, date(2026, 10, 30)), ("next friday, the 30th", MON, date(2026, 10, 30)),
    ("this weekend", MON, SAT), ("2026-10-30", MON, date(2026, 10, 30)),
])
def test_a_day_word_is_one_date(said, today, day):
    assert resolve_day(said, today) == ("date", day, None)


@pytest.mark.parametrize("said, first, second", [
    ("next friday", date(2026, 10, 23), date(2026, 10, 30)),
    ("brunch next sunday 11am", date(2026, 10, 25), date(2026, 11, 1)),
    ("next weekend", date(2026, 10, 24), date(2026, 10, 31)),
])
def test_next_weekday_still_ahead_this_week_is_ambiguous(said, first, second):
    assert resolve_day(said, MON) == ("ambiguous", None, (first, second))


@pytest.mark.parametrize("said", ["next week", "soon", "", "dinner at 7 may work", "sunny"])
def test_not_a_day(said):
    assert resolve_day(said, MON)[0] == "none"


def test_the_prompt_states_the_day_of_this_message_last():
    # the model did the arithmetic in its reply without calling a tool ("next Friday, October 23rd" / "October 30");
    # the day is worked out in code and stated last, so the unchanging start of the prompt stays cacheable
    from datetime import datetime, timezone
    from app.agents import prompt
    from app.services import clock
    with clock.frozen(datetime(2026, 10, 19, 17, 0, tzinfo=timezone.utc)):              # Mon Oct 19, noon Chicago
        asked = prompt.build_system_prompt("America/Chicago", "America/Chicago", "# This plan\n- x", None,
                                           "It's Minhae's birthday next Friday")
        plain = prompt.build_system_prompt("America/Chicago", "America/Chicago", "# This plan\n- x", None, "sounds good")
    assert asked.endswith('# The day in this message\n- "next friday" in this message could be Fri Oct 23 or '
                          'Fri Oct 30: ask which, once, before you use either day.')
    assert "# The day in this message" not in plain and plain == asked[:len(plain)]   # same prompt, one section added


@pytest.mark.parametrize("said, now, day", [
    ("saturday afternoon", "22:30", date(2026, 10, 31)),     # said on Saturday night: next Saturday
    ("this saturday evening", "22:30", date(2026, 10, 31)),
    ("saturday afternoon", "11:00", SAT),                     # still ahead today
    ("saturday", "22:30", SAT),                               # no time named: today
    ("tonight", "22:30", SAT),                                # today stays today
])
def test_a_weekday_whose_time_has_passed_today_is_next_week(said, now, day):
    assert resolve_day(said, SAT, now) == ("date", day, None)
