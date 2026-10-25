"""The plan's first time: the organizer's stated day and time is saved on a plan that has none (found by the
scenario runner: "dinner Friday at 8" was understood but never saved). No LLM.

Run with local Postgres up:  make test-db
"""

from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.agents import tools
from app.db.models import Plan, PlanParticipant
from app.db.session import session_scope
from app.persistence.plans import record_participants
from scripts.seed import sid

ANU, BESTE, MINHAE = str(sid("user", "anu")), str(sid("user", "beste")), str(sid("user", "minhae"))
FRIDAY = date.today() + timedelta(days=(4 - date.today().weekday()) % 7 + 7)       # a Friday next week or later


def cfg(chat, user=ANU, tz="America/Chicago", said="dinner Friday at 8pm"):
    return {"configurable": {"user_id": user, "thread_id": chat, "chat_id": chat, "user_timezone": tz,
                             "run": {"user_message": said}}}


def plan_of(chat):
    with session_scope() as s:
        p = s.scalar(select(Plan).where(Plan.thread_id == chat))
        return p.start_at.astimezone(ZoneInfo("America/Chicago")) if p.start_at else None, p.revision, p.version


def test_the_organizers_time_is_saved_without_a_confirmation_or_rsvp_reset(seeded):
    chat = "first-time-1"
    record_participants(chat, ANU, None, [ANU, BESTE])
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        s.scalar(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id, PlanParticipant.is_organizer.is_(False))
                 ).response_status = "accepted"
    _, revision, version = plan_of(chat)
    out = tools.set_plan_time.func(time_of_day="8pm", date=FRIDAY.isoformat(), config=cfg(chat))
    assert out["done"] is True and "needs_confirmation" not in out
    start, rev2, ver2 = plan_of(chat)
    assert (start.date(), start.strftime("%H:%M")) == (FRIDAY, "20:00") and rev2 == revision and ver2 == version + 1
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        statuses = {p.response_status for p in s.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id))}
    assert "accepted" in statuses                                   # nobody is asked again: nothing was agreed before


def test_a_named_time_and_a_pacific_user(seeded):
    chat = "first-time-2"
    record_participants(chat, BESTE, None, [BESTE, ANU])
    out = tools.set_plan_time.func(time_of_day="20:00", date=FRIDAY.isoformat(), config=cfg(chat, BESTE, "America/Los_Angeles"))
    assert out["done"] is True
    start, _, _ = plan_of(chat)
    assert start.strftime("%H:%M") == "20:00"                     # the clock time is the venue's (Chicago), not LA's


def test_a_plan_with_a_time_is_moved_only_with_the_organizers_yes(seeded):
    chat = "first-time-3"
    record_participants(chat, ANU, None, [ANU, BESTE])
    tools.set_plan_time.func(time_of_day="19:00", date=FRIDAY.isoformat(), config=cfg(chat))
    again = tools.set_plan_time.func(time_of_day="21:00", date=FRIDAY.isoformat(), config=cfg(chat, said="make it 9pm"))
    assert again["done"] is False and again["needs_confirmation"] is True                  # the same tool, the gate
    assert plan_of(chat)[0].strftime("%H:%M") == "19:00"


def test_someone_elses_time_is_a_suggestion_and_the_past_is_refused(seeded):
    chat = "first-time-4"
    record_participants(chat, ANU, None, [ANU, BESTE])
    other = tools.set_plan_time.func(time_of_day="20:00", date=FRIDAY.isoformat(), config=cfg(chat, BESTE))
    assert other["suggested"] is True and other["status"] == "open"                          # a suggestion for Anu
    past = tools.set_plan_time.func(time_of_day="20:00", date=(date.today() - timedelta(days=2)).isoformat(), config=cfg(chat))
    assert past["done"] is False and "past" in past["message"]
    assert plan_of(chat)[0] is None


def test_a_time_nobody_said_is_never_saved(seeded):
    # scenario runner: "let's do something Friday at my place" got a 7 PM the model picked
    chat = "first-time-5"
    record_participants(chat, ANU, None, [ANU, BESTE])
    out = tools.set_plan_time.func(time_of_day="19:00", date=FRIDAY.isoformat(),
                                   config=cfg(chat, said="let's do something Friday at my place"))
    assert out["done"] is False and "didn't say a time" in out["message"] and plan_of(chat)[0] is None
    assert tools.set_plan_time.func(time_of_day="20:00", date=FRIDAY.isoformat(), config=cfg(chat, said="8"))["done"] is True


def test_a_time_in_a_group_chat_with_no_plan_starts_the_plan_with_the_group(seeded):
    # scenario runner: "@SeatAll brunch Sunday 11am" hit "There is no plan in this chat yet", the model asked who's
    # coming, the time was lost and the later RSVP had no plan. The time now starts the plan, as a budget does.
    chat = str(sid("group-chat", "dinner_duo"))
    out = tools.set_plan_time.func(time_of_day="20:00", date=FRIDAY.isoformat(), config=cfg(chat, BESTE, said="dinner Friday 8pm"))
    assert out["done"] is True
    start, _, _ = plan_of(chat)
    assert (start.date(), start.strftime("%H:%M")) == (FRIDAY, "20:00")
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == chat))
        people = {str(p.user_id) for p in s.scalars(select(PlanParticipant).where(PlanParticipant.plan_id == plan.id))}
    assert str(plan.organizer_id) == BESTE and plan.group_id == sid("group", "dinner_duo")
    assert {BESTE, str(sid("user", "alberto"))} <= people                 # the whole group, as resolve_participants would


def test_no_time_said_and_no_plan_starts_nothing(seeded):
    chat = "first-time-6"
    out = tools.set_plan_time.func(time_of_day="19:00", date=FRIDAY.isoformat(), config=cfg(chat, said="let's hang out Friday"))
    assert out["done"] is False
    with session_scope() as s:
        assert s.scalar(select(Plan).where(Plan.thread_id == chat)) is None


def test_the_plan_block_names_the_next_step_from_the_plans_data(seeded):
    from app.agents import plan_context
    from app.persistence import plan_edits
    chat = "first-time-7"
    record_participants(chat, ANU, None, [ANU, BESTE])
    with session_scope() as s:
        pid = str(s.scalar(select(Plan).where(Plan.thread_id == chat)).id)
    assert "- Next step: no time yet: call check_availability" in plan_context.build(chat, pid, ANU)
    tools.set_plan_time.func(time_of_day="20:00", date=FRIDAY.isoformat(), config=cfg(chat))
    assert "- Next step: a time but no area chosen yet: find places across Chicago" in plan_context.build(
        chat, pid, ANU)                                                          # no area and no usual one: search Chicago
    plan_edits.set_area(pid, ANU, "Downtown")
    assert "- Next step: a time and an area (Downtown) but no places yet" in plan_context.build(chat, pid, ANU)
    home = {"restaurants": "none"}                                                # routing: at someone's home
    assert "Next step" not in plan_context.build(chat, pid, ANU, home)


def test_a_new_area_after_the_places_were_found_asks_for_a_new_search(seeded):
    from app.agents import plan_context
    from app.persistence import plan_edits
    from app.persistence.plans import record_options
    chat = "first-time-8"
    record_participants(chat, ANU, None, [ANU, BESTE])
    with session_scope() as s:
        pid = str(s.scalar(select(Plan).where(Plan.thread_id == chat)).id)
    tools.set_plan_time.func(time_of_day="20:00", date=FRIDAY.isoformat(), config=cfg(chat))
    record_options(chat, ANU, [{"place_id": "p-west", "name": "West Loop Place"}], pid)     # found with no area
    assert "search for places" not in plan_context.build(chat, pid, ANU)
    plan_edits.set_area(pid, ANU, "Downtown")
    assert ("- Next step: the places so far were found before an area was set; the plan's area is now Downtown"
            in plan_context.build(chat, pid, ANU))
    record_options(chat, ANU, [{"place_id": "p-down", "name": "Downtown Place"}], pid)      # searched again there
    assert "search for places" not in plan_context.build(chat, pid, ANU)                    # the vote is next now


def test_a_group_chat_with_no_plan_says_whose_chat_it_is(seeded):
    # zoo traces (routing off): "@SeatAll Lincoln Park Zoo on Saturday afternoon?" got "Who's joining you?" or
    # "Should I make a plan?": nothing told the agent this chat belongs to a group whose members are known
    from app.agents import plan_context
    from app.data import directory
    directory.refresh()
    line = plan_context._group_chat_line(str(sid("group-chat", "dinner_duo")))   # (another test made a plan there)
    assert "This is the Dinner Duo group's chat (" in line and "Alberto" in line and "Beste" in line
    assert "don't ask who's joining" in line
    assert plan_context._group_chat_line("private-no-plan") == ""                      # a private chat: nothing
    assert "group's chat" not in plan_context.build("private-no-plan", None, BESTE)


# A Monday from next week on, so the days these tests save are always ahead of the real clock ("is it past?" reads it).
MONDAY = date.today() + timedelta(days=7 - date.today().weekday())
FRI_THIS, FRI_NEXT = MONDAY + timedelta(days=4), MONDAY + timedelta(days=11)


def _nth(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _monday_noon():
    from datetime import datetime
    return datetime(MONDAY.year, MONDAY.month, MONDAY.day, 17, 0, tzinfo=ZoneInfo("UTC"))   # about noon in Chicago


def test_an_ambiguous_next_friday_is_asked_about_even_when_the_model_picked_a_date(seeded):
    # scenario traces: "next Friday" became Oct 23 in one run and Oct 30 in another (the model did the arithmetic)
    from app.services import clock
    chat = "days-1"
    record_participants(chat, ANU, None, [ANU, BESTE])
    from app.persistence.messages import save_message
    save_message(chat, ANU, "dinner next friday at 8pm")                            # the chat, as the app saves it
    with clock.frozen(_monday_noon()):
        out = tools.set_plan_time.func(time_of_day="8pm", date=FRI_THIS.isoformat(),
                                       config=cfg(chat, said="dinner next friday at 8pm"))
        assert out["done"] is False and out["ambiguous_day"] == [FRI_THIS.isoformat(), FRI_NEXT.isoformat()]
        assert f"{FRI_THIS:%a %b} {FRI_THIS.day} or {FRI_NEXT:%a %b} {FRI_NEXT.day}" in out["message"]
        assert f"the {_nth(FRI_THIS.day)}, or the {_nth(FRI_NEXT.day)}" in out["message"]
        assert plan_of(chat)[0] is None                                              # nothing saved on a guess
        answer = f"the {_nth(FRI_NEXT.day)}"
        save_message(chat, ANU, answer)
        done = tools.set_plan_time.func(time_of_day="8pm", date=answer, config=cfg(chat, said=answer))
    # the answer only picks the day; the 8pm is still the person's own, from their previous message
    assert done["done"] is True and plan_of(chat)[0].date() == FRI_NEXT
    assert plan_of(chat)[0].strftime("%H:%M") == "20:00"


def test_a_day_only_answer_never_borrows_someone_elses_time(seeded):
    # a group chat: other people's messages are in the same conversation, and only the sender's own words count
    from app.persistence.messages import save_message
    from app.services import clock
    chat = str(sid("group-chat", "dinner_duo"))
    save_message(chat, str(sid("user", "alberto")), "how about 9pm")
    with clock.frozen(_monday_noon()):
        answer = f"the {_nth(FRI_NEXT.day)}"
        out = tools.set_plan_time.func(time_of_day="9pm", date=answer, config=cfg(chat, BESTE, said=answer))
    # with no time of their own: refused, or (the plan has a time) the plan's own time is kept, never Alberto's 9pm
    shown = (out.get("confirmation") or {}).get("summary", "")
    assert out["done"] is False and ("didn't say a time" in out["message"] or (shown and "9:00 PM" not in shown))


def test_the_persons_day_words_are_worked_out_in_code(seeded):
    from app.services import clock
    chat = "days-2"
    record_participants(chat, ANU, None, [ANU, BESTE])
    with clock.frozen(_monday_noon()):
        out = tools.set_plan_time.func(time_of_day="8pm", date="friday", config=cfg(chat, said="dinner friday at 8pm"))
    assert out["done"] is True and plan_of(chat)[0].date() == FRI_THIS


def test_a_day_nobody_can_tell_is_refused_not_guessed(seeded):
    from app.services import clock
    chat = "days-3"
    record_participants(chat, ANU, None, [ANU, BESTE])
    with clock.frozen(_monday_noon()):
        out = tools.set_plan_time.func(time_of_day="8pm", date="sometime next week", config=cfg(chat, said="next week at 8pm"))
    assert out["done"] is False and "can't tell which day" in out["message"] and plan_of(chat)[0] is None


def test_the_organizers_stated_time_is_the_next_step_and_a_participants_is_not(seeded):
    from app.agents import plan_context
    chat = "said-when-1"
    record_participants(chat, ANU, None, [ANU, BESTE])                                # Anu organizes
    with session_scope() as s:
        pid = str(s.scalar(select(Plan).where(Plan.thread_id == chat)).id)
    organizer = plan_context.build(chat, pid, ANU, said_when="Sat Oct 24, evening")
    assert "- Next step: no time yet, and the organizer gave one in this message (Sat Oct 24, evening)" in organizer
    other = plan_context.build(chat, pid, BESTE, said_when="Sat Oct 24, evening")    # a suggestion, not the plan's time
    assert "- Next step: no time yet: call check_availability" in other


def test_check_availability_says_usual_times_are_not_calendars_and_who_to_ask(seeded):
    # "nobody's free Saturday" came from usual times: the answer now says what it is based on, and who to ask
    chat = "usual-1"
    record_participants(chat, ANU, None, [ANU, BESTE, MINHAE])
    saturday = FRIDAY + timedelta(days=1)
    tools.set_plan_time.func(time_of_day="19:00", date=saturday.isoformat(), config=cfg(chat, said="saturday at 7pm"))
    out = tools.check_availability.func(member_ids=[ANU, BESTE, MINHAE], config=cfg(chat))
    assert out["based_on"] in ("usual times only", "calendars and usual times")
    assert "say nothing about whether anyone is free or busy" in out["usual_times"]
    assert out["check_with"] and set(out["check_with"]) <= {"Anu", "Beste", "Minhae"}
    assert "the ones to check with" in out["check_with_note"]


def test_no_one_persons_usual_times_reach_the_model(seeded):
    # birthday trace: "Minhae usually prefers weekday evenings" came from resolve_participants' scheduling block
    out = tools.resolve_participants.func(person_names=["Minhae", "Anu"], config=cfg("usual-2", BESTE, said="dinner friday"))
    pref = out["scheduling"]["use_preferred_times"]
    assert all(isinstance(p, str) for p in pref)                                    # names only
    assert "weekday_evening" not in str(out["scheduling"]) and "weekend_morning" not in str(out["scheduling"])


def test_usual_times_are_never_handed_over_as_free_windows(seeded):
    # birthday trace: the list was named common_free_windows even when built only from usual times, and the reply said
    # "you, Anu, and Minhae are all free"; it is now named for what it is
    chat = "usual-3"
    record_participants(chat, ANU, None, [ANU, BESTE, MINHAE])
    out = tools.check_availability.func(member_ids=[ANU, BESTE, MINHAE], config=cfg(chat))
    assert out["based_on"] == "usual times only"                                     # nobody here has a calendar
    assert "common_free_windows" not in out and "within_usual_times" in out
    assert all("free" not in p for p in out["proposed_times"])


def test_moving_to_the_day_someone_suggested_accepts_their_suggestion(seeded):
    """test_001 (batch 4a run): the organizer said "ok, let's move it to Sunday at 6:30pm" for Anu's suggested Sunday,
    the model picked reschedule_plan, and the suggestion stayed open. One time tool: the move accepts it."""
    from app.db.models import PlanSuggestion
    from tests.db.confirm import confirm_flow
    chat = "first-time-suggest"
    saturday = FRIDAY + timedelta(days=1)
    record_participants(chat, ANU, None, [ANU, BESTE])
    tools.set_plan_time.func(time_of_day="19:00", date=FRIDAY.isoformat(), config=cfg(chat))
    tools.set_plan_time.func(time_of_day="20:00", date=saturday.isoformat(), config=cfg(chat, BESTE, said="saturday at 8?"))
    said = "ok, let's move it to saturday at 6:30pm"
    first = tools.set_plan_time.func(time_of_day="6:30pm", date=saturday.isoformat(), config=cfg(chat, said=said))
    assert first["needs_confirmation"] is True and "Beste's suggestion" in first["confirmation"]["summary"]
    done = confirm_flow(tools.set_plan_time, cfg(chat, said=said), time_of_day="6:30pm", date=saturday.isoformat())
    assert done["done"] is True
    start, _, _ = plan_of(chat)
    assert (start.date(), start.strftime("%H:%M")) == (saturday, "18:30")                 # the organizer's own time
    with session_scope() as s:
        assert [x.status for x in s.scalars(select(PlanSuggestion).join(Plan, Plan.id == PlanSuggestion.plan_id)
                                             .where(Plan.thread_id == chat))] == ["accepted"]


def test_a_day_alone_keeps_the_plans_time(seeded):
    """test_001 (batch 4b run): "can we do Sunday instead?" came with no time, the tool required one, and the agent
    asked "what time?" instead of recording the suggestion."""
    chat = "first-time-day-only"
    record_participants(chat, ANU, None, [ANU, BESTE])
    tools.set_plan_time.func(time_of_day="19:00", date=FRIDAY.isoformat(), config=cfg(chat))
    saturday = FRIDAY + timedelta(days=1)
    out = tools.set_plan_time.func(date=saturday.isoformat(), config=cfg(chat, BESTE, said="can we do saturday instead?"))
    assert out["suggested"] is True
    with session_scope() as s:
        from app.db.models import PlanSuggestion
        sug = s.scalars(select(PlanSuggestion).join(Plan, Plan.id == PlanSuggestion.plan_id).where(Plan.thread_id == chat)).one()
        local = sug.proposed_start_at.astimezone(ZoneInfo("America/Chicago"))
    assert (local.date(), local.strftime("%H:%M")) == (saturday, "19:00")
    assert tools.set_plan_time.func(config=cfg("first-time-nothing"))["done"] is False                 # nothing given
