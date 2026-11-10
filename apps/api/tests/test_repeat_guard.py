"""The repeat guard: the same call with the same answer is not made over and over in one turn. No database, no LLM."""

from app.agents import repeat_guard as g


def turn():
    """The kwargs a tool gets inside an agent run whose guard is on (the runner starts it for each pass)."""
    run = {}
    g.start(run)
    return {"configurable": {"run": run}}


def call(config, name="get_plan_status", answer=None, **details):
    """One call through the guard: (what the model got, whether the tool itself ran)."""
    kwargs = {**details, "config": config}
    stop = g.before(name, kwargs)
    if stop is not None:
        return stop, False
    return g.after(name, kwargs, answer if answer is not None else {"done": False, "next": "vote"}), True


def test_the_same_answer_twice_is_marked_and_the_third_identical_call_is_not_run():
    config = turn()
    first, ran1 = call(config, "set_plan_time", date="Sunday", time_of_day="6:30pm")
    second, ran2 = call(config, "set_plan_time", date="Sunday", time_of_day="6:30pm")
    third, ran3 = call(config, "set_plan_time", date="Sunday", time_of_day="6:30pm")
    assert ran1 and ran2 and not ran3
    assert "repeated" not in first
    assert second["repeated"] is True and "Reply now" in second["repeat_note"]
    assert g.stopped(third) and third["done"] is False and "reply" in third["message"]
    assert not g.stopped(first) and not g.stopped(second)


def test_a_call_whose_answer_keeps_changing_always_runs():
    config = turn()
    for votes in range(6):                              # get_plan_status after each vote: a real change every time
        out, ran = call(config, answer={"votes": votes})
        assert ran and "repeated" not in out


def test_a_change_resets_the_count():
    config = turn()
    call(config, answer={"votes": 0})
    call(config, answer={"votes": 1})
    call(config, answer={"votes": 1})                   # the same as the last one: marked, still ran
    out, ran = call(config, answer={"votes": 1})        # two identical answers in a row: not run
    assert not ran and g.stopped(out)


def test_different_details_or_another_tool_are_different_calls():
    config = turn()
    for _ in range(2):
        call(config, "set_plan_time", date="Sunday")
    assert call(config, "set_plan_time", date="Saturday")[1]
    assert call(config, "check_weather", date="Sunday")[1]
    assert not call(config, "set_plan_time", date="Sunday")[1]


def test_times_and_the_guards_own_marks_do_not_make_an_answer_different():
    config = turn()
    call(config, answer={"summary": "Move it", "expires_in_minutes": 10, "created_at": "12:00:01"})
    call(config, answer={"summary": "Move it", "expires_in_minutes": 9, "created_at": "12:00:02", "repeated": True})
    assert not call(config, answer={"summary": "Move it", "created_at": "12:00:03"})[1]


def test_each_pass_starts_afresh():
    config = turn()
    for _ in range(2):
        call(config)
    g.start(config["configurable"]["run"])              # the extra pass a reply with an unbacked claim gets
    assert call(config)[1]


def test_a_tool_called_outside_an_agent_run_is_never_guarded():
    for config in (None, {}, {"configurable": {}}, {"configurable": {"run": {}}}):     # the last: guard never started
        for _ in range(5):
            assert call(config)[1]


def test_the_injected_config_is_not_part_of_the_call():
    a, b = turn(), turn()
    assert g.call_key("t", {"x": 1, "config": a}) == g.call_key("t", {"x": 1, "config": b})
