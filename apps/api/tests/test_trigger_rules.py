"""Event-driven nudge rules are pure functions of (facts, now): no database, no LLM."""

from datetime import datetime, timedelta, timezone

import pytest

from app.agents import triggers as tr

NOW = datetime(2026, 10, 12, 18, 0, tzinfo=timezone.utc)
CFG = {"pending_hours": 24, "approaching_hours": 24, "cooldown_minutes": 120, "max_per_plan": 4}


def _facts(**over):
    f = {
        "status": "planning", "when": "Tue Oct 13, 7:00 PM", "booking": None, "open_suggestions": 0,
        "start_at": None, "pending_since": {},
        "rsvp": {"participants": 3, "accepted": 3, "declined": 0, "pending": 0, "pending_names": []},
        "votes": {"options": [{"option_id": "a", "name": "Alpha", "votes": 2}, {"option_id": "b", "name": "Beta", "votes": 1}],
                  "voted": 3, "eligible": 3, "all_voted": True, "not_voted_names": [],
                  "leading": [{"option_id": "a", "name": "Alpha"}]},
    }
    for key, value in over.items():
        f[key] = {**f[key], **value} if isinstance(value, dict) and isinstance(f.get(key), dict) and f[key] else value
    return f


def _kinds(f, now=NOW):
    return [fire.kind for fire in tr.evaluate(f, now, CFG)]


def test_everyone_answered_and_a_clear_winner():
    assert _kinds(_facts()) == ["vote_winner", "all_responded"]
    winner = tr.vote_winner(_facts(), NOW, CFG)
    assert winner.fingerprint == "a" and winner.alert == "ready_to_book" and winner.notify == "organizer"


def test_a_tie_only_once_everyone_has_voted():
    tie = {"leading": [{"option_id": "b", "name": "Beta"}, {"option_id": "a", "name": "Alpha"}]}
    fire = tr.vote_tie(_facts(votes=tie), NOW, CFG)
    assert fire.fingerprint == "a,b" and "Beta and Alpha" in fire.event      # same tie, same fingerprint, any order
    assert tr.vote_tie(_facts(votes={**tie, "all_voted": False}), NOW, CFG) is None
    assert tr.vote_winner(_facts(votes=tie), NOW, CFG) is None


def test_nobody_is_nudged_about_answers_while_someone_is_pending_or_alone():
    assert tr.all_responded(_facts(rsvp={"pending": 1}), NOW, CFG) is None
    assert tr.all_responded(_facts(rsvp={"participants": 1}), NOW, CFG) is None


def test_someone_silent_past_the_limit_gets_a_reminder():
    since = {"Beste": NOW - timedelta(hours=25), "Maya": NOW - timedelta(hours=2)}
    fire = tr.pending_too_long(_facts(pending_since=since), NOW, CFG)
    assert fire.fingerprint == "Beste" and fire.notify == "pending" and "1 person hasn't" in fire.event
    assert tr.pending_too_long(_facts(pending_since={"Maya": NOW - timedelta(hours=2)}), NOW, CFG) is None


def test_an_unsettled_plan_that_starts_soon_comes_first():
    soon = _facts(start_at=NOW + timedelta(hours=5), rsvp={"pending": 1, "pending_names": ["Beste"]})
    assert _kinds(soon)[0] == "start_approaching"
    assert tr.start_approaching(_facts(start_at=NOW + timedelta(hours=5)), NOW, CFG) is None     # settled: quiet
    later = _facts(start_at=NOW + timedelta(days=3), rsvp={"pending": 1, "pending_names": ["Beste"]})
    assert tr.start_approaching(later, NOW, CFG) is None
    past = _facts(start_at=NOW - timedelta(hours=1), rsvp={"pending": 1, "pending_names": ["Beste"]})
    assert tr.start_approaching(past, NOW, CFG) is None


def test_booked_or_closed_plans_never_fire():
    assert _kinds(_facts(status="booked")) == []
    assert _kinds(_facts(booking={"status": "confirmed", "venue": "Alpha"})) == []
    assert _kinds(_facts(status="cancelled")) == []


def test_the_fallback_message_never_needs_the_model():
    plan = {"plan_id": "p", "organizer_name": "Alberto"}
    fire = tr.vote_winner(_facts(), NOW, CFG)

    def broken(*_):
        raise RuntimeError("no Gemini here")
    text, model = tr.compose(plan, fire, broken)
    assert model == "fallback" and "Alberto" in text
    from app.db.models.plans import TRIGGER_KINDS
    assert set(tr.FALLBACK) == set(TRIGGER_KINDS)                    # every kind has a fixed sentence


# ── S24e: the weather nudge ──────────────────────────────────────────────────────────────────────────────────

RAIN = {"status": "ok", "risk": "rain", "summary": "Showers Likely", "precip_chance": 70, "temp_f": 52, "temp_high_f": 54,
        "wind_mph": 12}
WCFG = {**CFG, "weather_hours": 24}


def _weather(**over):
    f = _facts(status="booked", booking={"status": "confirmed"}, start_at=NOW + timedelta(hours=20),
               weather_exposed=True, weather_reasons=["outdoor seating"], weather=dict(RAIN))
    f.update(over)
    return f


def test_rain_a_day_before_a_booked_outdoor_plan_fires_once_per_day_and_risk():
    fire = tr.weather_risk(_weather(), NOW, WCFG)
    assert fire.kind == "weather_risk" and fire.fingerprint == "2026-10-13:rain" and fire.notify == "everyone"
    assert "rain is likely (Showers Likely; 70% chance of rain; 52–54°F; wind up to 12 mph)" in fire.event
    assert fire.event.endswith("and the place has outdoor seating.")
    cold = tr.weather_risk(_weather(weather={**RAIN, "risk": "cold"}), NOW, WCFG)
    assert cold.fingerprint == "2026-10-13:cold"                      # a changed risk is a new state: once more


def test_the_weather_nudge_is_the_only_rule_for_a_booked_plan_and_comes_first():
    assert [f.kind for f in tr.evaluate(_weather(), NOW, WCFG)] == ["weather_risk"]
    ready = _weather(status="ready_to_book", booking=None)
    assert [f.kind for f in tr.evaluate(ready, NOW, WCFG)][0] == "weather_risk"


@pytest.mark.parametrize("over", [
    {"weather": {**RAIN, "risk": "none"}},                            # nice weather
    {"weather": {"status": "unknown", "risk": "none"}},               # NWS down: never guess
    {"weather": {"status": "too_far_ahead", "risk": "none"}},
    {"weather_exposed": False},                                       # an indoor place
    {"start_at": NOW + timedelta(hours=30)},                          # not within a day yet
    {"start_at": NOW - timedelta(hours=1)},                           # already started
    {"status": "planning", "booking": None},                          # not settled yet
])
def test_no_weather_nudge(over):
    assert tr.weather_risk(_weather(**over), NOW, WCFG) is None


def test_the_fallback_sentence_reads_naturally():
    fire = tr.weather_risk(_weather(), NOW, WCFG)
    text, model = tr.compose({"plan_id": "p", "organizer_name": "Anu"}, fire, writer=lambda *a: 1 / 0)
    assert model == "fallback" and text.startswith("Heads up: the forecast for") and "indoor backup" in text
