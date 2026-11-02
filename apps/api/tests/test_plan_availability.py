"""S15c: who is free when, from calendar / entered times / preferred times (pure, fixed clock)."""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.services import plan_availability as pa

TZ = "America/Chicago"
Z = ZoneInfo(TZ)
NOW = datetime(2026, 10, 12, 8, 0, tzinfo=Z)          # a Monday morning
# usual times are stored per day (migration 0011)
WEEKDAY_EVENINGS = [f"{d}_evening" for d in ("monday", "tuesday", "wednesday", "thursday", "friday")]
WEEKEND_MORNINGS = ["saturday_morning", "sunday_morning"]


def at(day: int, hour: int, minute: int = 0):
    return datetime(2026, 10, day, hour, minute, tzinfo=Z)


def labels(result):
    return [w["label"] for w in result["windows"]]


def test_each_person_is_covered_by_their_best_source_and_the_free_times_intersect():
    people = [
        {"name": "Cal", "busy": [(at(13, 9), at(13, 17))], "slots": None, "preferred": None},                  # Tue busy until 5pm
        {"name": "Slo", "busy": None, "slots": [(at(13, 13), at(13, 20))], "preferred": WEEKDAY_EVENINGS},  # entered times win over preferences
        {"name": "Pre", "busy": None, "slots": None, "preferred": WEEKDAY_EVENINGS},                        # Tue 5-10pm
    ]
    r = pa.compute(people, TZ, NOW)
    assert r["sources"] == {"calendar": ["Cal"], "slots": ["Slo"], "preferred_times": ["Pre"], "none": []}
    assert labels(r) == ["Tue Oct 13 · 5:00 PM–8:00 PM CDT"]
    assert r["proposals"] == []                                                       # everyone is covered and there is overlap


def test_a_calendar_beats_entered_times_even_when_it_is_empty():
    people = [{"name": "Cal", "busy": [], "slots": [(at(13, 13), at(13, 14))], "preferred": WEEKEND_MORNINGS}]
    r = pa.compute(people, TZ, NOW)
    assert r["sources"]["calendar"] == ["Cal"] and r["sources"]["slots"] == []
    assert len(r["windows"]) == pa.DAYS_AHEAD                                      # free all day, each of the 7 days


def test_someone_with_no_information_means_proposed_times_are_offered_too():
    people = [{"name": "Pre", "busy": None, "slots": None, "preferred": WEEKDAY_EVENINGS},
              {"name": "Nobody", "busy": None, "slots": None, "preferred": None}]
    r = pa.compute(people, TZ, NOW)
    assert r["sources"]["none"] == ["Nobody"] and r["windows"]                           # the known people still get windows
    assert 2 <= len(r["proposals"]) <= 3
    # Pre has only usual times: each proposed time fits them, which is counted apart from "free" (that needs a calendar)
    assert all(p["fits_usual_times"] == 1 and p["of_usual"] == 1 and p["free"] == 0 and p["of"] == 0 for p in r["proposals"])
    assert all("7:00 PM–9:00 PM" in p["label"] for p in r["proposals"])


def test_no_overlap_still_offers_the_best_three_evenings():
    people = [{"name": "Mon", "busy": None, "slots": [(at(13, 9), at(13, 12))], "preferred": None},
              {"name": "Wed", "busy": None, "slots": [(at(15, 9), at(15, 12))], "preferred": None}]
    r = pa.compute(people, TZ, NOW)
    assert r["windows"] == [] and "No common time is known yet" in r["note"]
    assert len(r["proposals"]) == 3 and [p["start"] for p in r["proposals"]] == sorted(p["start"] for p in r["proposals"])


def test_proposals_prefer_friday_saturday_sunday_evenings_when_everyone_is_free():
    r = pa.compute([{"name": "Nobody", "busy": None, "slots": None, "preferred": None}], TZ, NOW)
    days = [datetime.fromisoformat(p["start"]).astimezone(Z).strftime("%a") for p in r["proposals"]]
    assert days == ["Fri", "Sat", "Sun"]


def test_short_gaps_are_dropped_and_weekend_preferences_only_apply_to_weekends():
    short = pa.compute([{"name": "A", "busy": None, "slots": [(at(13, 10), at(13, 10, 30))], "preferred": None}], TZ, NOW)
    assert short["windows"] == []                                                       # half an hour is not a window
    wk = pa.compute([{"name": "B", "busy": None, "slots": None, "preferred": WEEKEND_MORNINGS}], TZ, NOW)
    assert labels(wk) == ["Sat Oct 17 · 9:00 AM–12:00 PM CDT", "Sun Oct 18 · 9:00 AM–12:00 PM CDT"]


def test_nobody_asked_means_no_windows_and_a_note():
    r = pa.compute([], TZ, NOW)
    assert r["windows"] == [] and len(r["proposals"]) == 3


def test_windows_say_what_they_are_based_on():
    cal = {"name": "Cal", "busy": [], "slots": None, "preferred": None}
    pre = {"name": "Pre", "busy": None, "slots": None, "preferred": WEEKDAY_EVENINGS}
    assert pa.compute([cal], TZ, NOW)["based_on"] == "calendars"
    assert pa.compute([cal, pre], TZ, NOW)["based_on"] == "calendars and usual times"
    assert pa.compute([pre], TZ, NOW)["based_on"] == "usual times only"
    assert pa.compute([], TZ, NOW)["based_on"] == "nothing yet"


def test_a_time_outside_someones_usual_times_means_asking_them_not_calling_them_busy():
    # test_001 traces: "this Saturday evening" for a group that usually goes out on weekday evenings became "nobody's
    # free Saturday". Usual times are a preference: Saturday isn't busy, it is just not known to work for them.
    pre = {"name": "Pre", "busy": None, "slots": None, "preferred": WEEKDAY_EVENINGS}
    cal = {"name": "Cal", "busy": [], "slots": None, "preferred": None}
    nobody = {"name": "Nobody", "busy": None, "slots": None, "preferred": None}
    saturday, tuesday = at(17, 19), at(13, 19)
    assert pa.compute([pre, cal], TZ, NOW, at=saturday)["check_with"] == ["Pre"]   # a calendar is never asked
    assert pa.compute([pre, cal], TZ, NOW, at=tuesday)["check_with"] == []          # their usual time: fine
    assert pa.compute([pre, nobody], TZ, NOW, at=tuesday)["check_with"] == ["Nobody"]


def test_with_no_time_yet_they_are_asked_only_when_nothing_is_in_common():
    weekdays = {"name": "Wkd", "busy": None, "slots": None, "preferred": WEEKDAY_EVENINGS}
    weekends = {"name": "Wke", "busy": None, "slots": None, "preferred": WEEKEND_MORNINGS}
    assert pa.compute([weekdays, dict(weekdays, name="Wkd2")], TZ, NOW)["check_with"] == []
    assert sorted(pa.compute([weekdays, weekends], TZ, NOW)["check_with"]) == ["Wkd", "Wke"]   # nothing in common


def test_entered_times_are_named_as_such_and_usual_times_never_as_free():
    entered = {"name": "Slo", "busy": None, "slots": [(at(13, 17), at(13, 20))], "preferred": None}
    pre = {"name": "Pre", "busy": None, "slots": None, "preferred": WEEKDAY_EVENINGS}
    assert pa.compute([entered], TZ, NOW)["based_on"] == "entered times"
    usual_only = pa.compute([pre], TZ, NOW)
    assert "free" not in usual_only["note"].split(":")[0] and "says nothing about whether anyone is free" in usual_only["note"]


def test_a_day_asked_about_is_checked_alone_even_weeks_ahead():
    """Only the next 7 days were checked, so "can everyone do the 20th?" three weeks out had no answer (batch 4)."""
    from datetime import date, timedelta
    day = NOW.astimezone(Z).date() + timedelta(days=21)
    bounds = pa.bounds_for(NOW, Z, day=day)
    assert [b[0].date() for b in bounds] == [day] and bounds[0][0].hour == pa.DAY_START
    assert pa.bounds_for(NOW, Z, day=date(2020, 1, 1)) == []                                   # past: nothing
    assert pa.bounds_for(NOW, Z, day=day + timedelta(days=pa.MAX_DAYS_AHEAD)) == []           # too far


def test_the_plans_own_day_is_checked_when_it_is_beyond_the_week():
    from datetime import timedelta
    at = NOW + timedelta(days=20)
    days = [b[0].date() for b in pa.bounds_for(NOW, Z, at=at)]
    assert len(days) == pa.DAYS_AHEAD + 1 and days[-1] == at.astimezone(Z).date()
    assert len(pa.bounds_for(NOW, Z, at=NOW + timedelta(days=2))) == pa.DAYS_AHEAD           # within the week: as before


# ── counts(): the time picker's "x of y free" ──────────────────────────────────────────────────────────────────────

def slot(result, label_start):
    """The counted time whose label starts with e.g. "Tue Oct 13 · 7:00 PM"."""
    return next(t for t in result["times"] if t["label"].startswith(label_start))


def test_counts_say_how_many_are_free_at_each_start_time_from_calendars_and_entered_times():
    people = [
        {"name": "Cal", "busy": [(at(13, 17), at(13, 19, 30))], "slots": None, "preferred": None},   # Tue busy 5-7:30pm
        {"name": "Slo", "busy": None, "slots": [(at(13, 18), at(13, 22))], "preferred": None},        # Tue free 6-10pm
    ]
    r = pa.counts(people, TZ, NOW, days=3)
    assert slot(r, "Tue Oct 13 · 7:00 PM") == {**slot(r, "Tue Oct 13 · 7:00 PM"), "free": 1, "of": 2}   # Cal still busy at 7
    assert slot(r, "Tue Oct 13 · 8:00 PM")["free"] == 2                                                # both free 8-10pm
    assert slot(r, "Tue Oct 13 · 12:00 PM")["free"] == 1                                               # Slo only entered evening times
    assert r["people"] == 2 and r["unknown"] == 0


def test_usual_times_are_counted_apart_and_people_with_nothing_are_unknown():
    people = [
        {"name": "Pre", "busy": None, "slots": None, "preferred": WEEKDAY_EVENINGS},
        {"name": "Nob", "busy": None, "slots": None, "preferred": None},
    ]
    t = slot(pa.counts(people, TZ, NOW, days=2), "Tue Oct 13 · 7:00 PM")
    assert (t["free"], t["of"], t["fits_usual_times"], t["of_usual"]) == (0, 0, 1, 1)        # a usual time is never "free"
    assert pa.counts(people, TZ, NOW, days=2)["unknown"] == 1


def test_counts_skip_times_already_gone_and_cover_each_day_asked_for():
    r = pa.counts([{"name": "Cal", "busy": [], "slots": None, "preferred": None}], TZ, at(12, 12, 30), days=2)
    today = [t["label"] for t in r["times"] if t["label"].startswith("Mon Oct 12")]
    assert today == [l for l in today if not l.startswith(("Mon Oct 12 · 10:00", "Mon Oct 12 · 12:00"))]   # 10am and noon are past
    assert {t["label"][:10] for t in r["times"]} == {"Mon Oct 12", "Tue Oct 13"}
    assert all(t["free"] == 1 and t["of"] == 1 for t in r["times"])                                   # an empty calendar is free


# --- how well the group's time fits one event (counts only) --------------------------------------------------------------

def people_for_event():
    return [
        {"name": "Cal", "busy": [(at(13, 18), at(13, 20))], "slots": None, "preferred": None},          # busy 6-8pm Tuesday
        {"name": "Free", "busy": [], "slots": None, "preferred": None},                                    # calendar, nothing booked
        {"name": "Slo", "busy": None, "slots": [(at(13, 17), at(13, 23))], "preferred": None},            # entered 5-11pm
        {"name": "Usu", "busy": None, "slots": None, "preferred": ["tuesday_evening"]},                    # usually free Tuesday evenings
        {"name": "Nobody", "busy": None, "slots": None, "preferred": None},                                # nothing known
    ]


def test_an_event_is_scored_by_who_is_free_for_all_of_it():
    r = pa.fit(people_for_event(), TZ, at(13, 19), at(13, 21), NOW)          # 7-9pm: Cal is busy until 8
    assert (r["free"], r["of"], r["fits_usual_times"], r["of_usual"], r["unknown"]) == (2, 3, 1, 1, 1)
    assert r["score"] == round(100 * (2 + 0.5 * 1) / 4)                      # usual times count half; the unknown are not in the score
    r = pa.fit(people_for_event(), TZ, at(13, 20), at(13, 22), NOW)          # 8-10pm: all three are free
    assert r["free"] == 3 and r["score"] == round(100 * (3 + 0.5) / 4)


def test_an_event_with_no_end_takes_two_hours_and_one_nobody_knows_has_no_score():
    assert pa.fit(people_for_event(), TZ, at(13, 18), None, NOW)["free"] == 2                 # Cal's 6-8 busy slot covers it
    nothing = pa.fit([{"name": "N", "busy": None, "slots": None, "preferred": None}], TZ, at(13, 19), None, NOW)
    assert nothing["score"] is None and nothing["unknown"] == 1


def test_an_event_that_is_over_scores_nothing():
    assert pa.fit(people_for_event(), TZ, at(11, 19), at(11, 21), NOW)["score"] is None


def test_a_run_of_days_keeps_the_best_day():
    cal = {"name": "Cal", "busy": [(at(d, 9), at(d, 22)) for d in range(13, 17)], "slots": None, "preferred": None}   # busy Tue-Fri
    free = {"name": "Free", "busy": [], "slots": None, "preferred": None}
    r = pa.fit([cal, free], TZ, at(13, 10), at(30, 17), NOW)                                    # an exhibit through Oct 30
    assert r["free"] == 2 and r["score"] == 100                                                  # both are free on a later day
    short = pa.fit([cal, free], TZ, at(13, 10), at(15, 17), NOW)                                 # but the run ends Thursday
    assert short["free"] == 1 and short["score"] == 50


def test_an_event_with_no_listed_time_is_scored_on_the_best_usual_start_that_day():
    free = {"name": "Free", "busy": [], "slots": None, "preferred": None}
    cal = {"name": "Cal", "busy": [(at(13, 9), at(13, 22))], "slots": None, "preferred": None}      # busy all day Tuesday
    day = at(13, 0)                                                                                    # midnight: how an all-day event is stored
    assert pa.fit([free, cal], TZ, day, None, NOW, all_day=True)["score"] == 50                       # one of two can go some time that day
    assert pa.fit([free, cal], TZ, day, None, NOW)["score"] == 100                                     # without the flag only 00:00-02:00 was checked
    only_free = pa.fit([free], TZ, day, None, NOW, all_day=True)
    assert only_free["free"] == 1 and only_free["score"] == 100


def test_a_single_day_is_only_that_day():
    # Monday 12th: Wednesday evening only, not every weekday evening
    out = pa.compute([{"name": "Wed", "busy": None, "slots": None, "preferred": ["wednesday_evening"]}], TZ, NOW)
    assert out["windows"] and all(datetime.fromisoformat(w["start"]).astimezone(Z).weekday() == 2 for w in out["windows"])
