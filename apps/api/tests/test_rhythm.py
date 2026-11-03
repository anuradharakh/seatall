"""The rhythm rules (app/services/rhythm.py, readiness plan C7): labels, the learned gap, when a group is overdue."""

from datetime import datetime, timedelta, timezone

from app.services import rhythm

NOW = datetime(2026, 11, 2, 18, tzinfo=timezone.utc)
ago = lambda days: NOW - timedelta(days=days)


def test_stated_labels():
    assert rhythm.stated_label({"frequency": "weekly", "day": "thu"}) == "Thursdays"
    assert rhythm.stated_label({"frequency": "biweekly", "day": "sat"}) == "every other Saturday"
    assert rhythm.stated_label({"frequency": "monthly", "day": "wed"}) == "monthly on Wednesdays"
    assert rhythm.stated_label({"frequency": "monthly"}) == "monthly"
    assert rhythm.stated_label({"frequency": "yearly"}) is None and rhythm.stated_label(None) is None


def test_a_rhythm_is_learned_only_from_three_outings_and_ignores_one_long_break():
    assert rhythm.learned_days([ago(30), ago(2)]) is None
    assert rhythm.learned_days([ago(90), ago(60), ago(30)]) == 30
    assert rhythm.learned_days([ago(200), ago(63), ago(56), ago(49)]) == 7          # one long break, then weekly
    assert rhythm.learned_label(7) == "about weekly" and rhythm.learned_label(28) == "about monthly"
    assert rhythm.learned_label(21) == "about every 3 weeks" and rhythm.learned_label(14) == "about every two weeks"


def test_overdue_needs_a_rhythm_a_last_outing_slack_and_nothing_planned():
    weekly = {"frequency": "weekly", "day": "thu"}
    assert rhythm.summarize([ago(20)], weekly, False, NOW)["overdue"] is True          # 20 > 7 × 1.25
    assert rhythm.summarize([ago(8)], weekly, False, NOW)["overdue"] is False          # within the slack
    assert rhythm.summarize([ago(20)], weekly, True, NOW)["overdue"] is False          # something is being planned
    assert rhythm.summarize([], weekly, False, NOW)["overdue"] is False                # never went out: nothing to compare
    assert rhythm.summarize([ago(80), ago(50), ago(20)], None, False, NOW) == {
        "label": "about monthly", "source": "learned", "period_days": 30, "outings": 3,
        "last_at": ago(20).isoformat(), "days_since": 20, "overdue": False}
    assert rhythm.summarize([ago(100), ago(70), ago(40)], None, False, NOW)["overdue"] is True
    stated_wins = rhythm.summarize([ago(90), ago(60), ago(30)], {"frequency": "weekly"}, False, NOW)
    assert stated_wins["source"] == "stated" and stated_wins["label"] == "weekly" and stated_wins["overdue"] is True
