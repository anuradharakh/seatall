"""Decision log: every agent decision is an activity_events row the eval phase can read back (no LLM needed).

Run with local Postgres up:  make test-db
"""

from sqlalchemy import select

from app.agents import decisions
from app.agents.tools import resolve_participants
from app.db.models import ActivityEvent, Plan
from app.db.session import session_scope
from scripts.seed import sid

ALBERTO = str(sid("user", "alberto"))
CHAT = str(sid("group-chat", "dinner_duo"))
FIELDS = {"point", "plan_id", "conversation_id", "user_id", "input_summary", "output",
          "confidence", "route", "latency_ms", "model"}


def _plan_id(seeded) -> str:
    resolve_participants.func(config={"configurable": {"user_id": ALBERTO, "thread_id": CHAT}}, people_text="")
    with session_scope() as s:
        return str(s.scalar(select(Plan.id).where(Plan.thread_id == CHAT)))


def test_a_decision_is_saved_with_every_eval_field(seeded):
    plan_id = _plan_id(seeded)
    with decisions.timed() as t:
        pass
    row_id = decisions.log_decision("trigger", plan_id=plan_id, conversation_id=CHAT, user_id=ALBERTO,
                                    input_summary="2 of 2 responded", output={"rule": "all_responded"},
                                    confidence=1.0, route="post", latency_ms=t["ms"], model=None)
    assert row_id is not None and isinstance(t["ms"], int)

    with session_scope() as s:
        row = s.get(ActivityEvent, row_id)
        assert (row.type, row.actor_type, str(row.plan_id)) == ("agent_decision", "agent", plan_id)
        assert set(row.payload) == FIELDS
        assert row.payload["output"] == {"rule": "all_responded"} and row.payload["route"] == "post"


def test_decisions_read_back_by_plan_conversation_and_point(seeded):
    plan_id = _plan_id(seeded)
    decisions.log_decision("booking_guard", plan_id=plan_id, conversation_id=CHAT, output="needs_confirmation")
    decisions.log_decision("reply_classifier", conversation_id="other-chat", output="chatter")

    mine = decisions.decisions(plan_id=plan_id)
    assert [d["point"] for d in mine][-1] == "booking_guard"
    assert all(d["plan_id"] == plan_id for d in mine)
    assert [d["output"] for d in decisions.decisions(conversation_id="other-chat")] == ["chatter"]
    assert all(d["point"] == "booking_guard" for d in decisions.decisions(point="booking_guard"))
    assert decisions.decisions(plan_id="not-a-uuid") == []


def test_logging_never_raises_and_trims_long_summaries(seeded, monkeypatch):
    row_id = decisions.log_decision("gate", input_summary="x" * 5000)
    with session_scope() as s:
        assert len(s.get(ActivityEvent, row_id).payload["input_summary"]) == decisions.MAX_SUMMARY_CHARS

    def broken():
        raise RuntimeError("database down")
    monkeypatch.setattr(decisions, "session_scope", broken)
    assert decisions.log_decision("gate", output="x") is None     # logged and swallowed, the turn goes on
