"""S8c gate: the agent runs on @SeatAll only, one run at a time per conversation, knows the speaker.

The agent itself is replaced by a fake (no Gemini); everything around it is real.
Run with local Postgres up:  make test-db
"""

import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents import runner
from app.chat import agent_runner
from app.db.models import Message
from app.db.session import session_scope
from scripts.seed import sid

ALBERTO = str(sid("user", "alberto"))
GROUP_CHAT = str(sid("group-chat", "dinner_duo"))
ASSISTANT = str(sid("assistant", "alberto"))


@pytest.fixture
def agent_calls(seeded, monkeypatch):
    calls = []

    def fake(user_id, thread, message, tz=None, shared=False, persist=True, plan_id=None, background=None):
        calls.append({"user": user_id, "thread": thread, "message": message, "shared": shared, "persist": persist,
                      "background": background, "start": time.time()})
        time.sleep(calls[-1].get("sleep", 0))
        yield "step", {"type": "step", "text": "thinking"}
        yield "result", {"type": "result", "reply": f"agent heard: {message}",
                         "places": [{"option_id": "o-1", "name": "Alpha", "address": "1 A St", "rating": 4.5, "junk": "x"}]}
        calls[-1]["end"] = time.time()

    monkeypatch.setattr(runner, "run_agent_stream", fake)
    return calls


@pytest.fixture
def client(seeded):
    from main import app
    return TestClient(app)


def history(conv):
    with session_scope() as s:
        return list(s.scalars(select(Message).where(Message.conversation_id == conv).order_by(Message.id)))


def post(client, conv, text, user=ALBERTO):
    return client.post(f"/api/conversations/{conv}/messages", params={"user_id": user}, json={"text": text})


def test_group_message_without_a_mention_does_not_run_the_agent(client, agent_calls):
    post(client, GROUP_CHAT, "just chatting, no bot needed")
    assert agent_calls == []


def test_mention_runs_the_agent_once_with_the_speaker_and_saves_a_reply_with_options(client, agent_calls):
    r = post(client, GROUP_CHAT, "@SeatAll find us dinner")
    assert r.status_code == 200
    (call,) = agent_calls
    assert (call["user"], call["thread"], call["shared"], call["persist"]) == (ALBERTO, GROUP_CHAT, True, False)

    last = history(__import__("uuid").UUID(GROUP_CHAT))[-2:]
    assert [m.sender_type for m in last] == ["user", "agent"]          # the user's message is saved once
    assert last[1].text == "agent heard: @SeatAll find us dinner"
    assert last[1].card_type == "options" and last[1].card == {"venues": [
        {"option_id": "o-1", "name": "Alpha", "address": "1 A St", "rating": 4.5}]}   # only known card fields


def test_assistant_conversation_always_runs_the_agent_unshared(client, agent_calls):
    post(client, ASSISTANT, "plan me a quiet dinner")
    (call,) = agent_calls
    assert (call["thread"], call["shared"]) == (ASSISTANT, False)


def test_one_run_per_conversation_at_a_time(seeded, monkeypatch):
    spans = []

    def slow(user_id, thread, message, tz=None, shared=False, persist=True, plan_id=None, background=None):
        start = time.time()
        time.sleep(0.4)
        spans.append((start, time.time()))
        yield "result", {"type": "result", "reply": "ok", "places": []}

    monkeypatch.setattr(runner, "run_agent_stream", slow)
    threads = [threading.Thread(target=agent_runner.run_for_message, args=(GROUP_CHAT, ALBERTO, f"@SeatAll {i}")) for i in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    spans.sort()
    assert len(spans) == 3 and all(spans[i][1] <= spans[i + 1][0] + 0.01 for i in range(2))   # no overlap


def test_a_failing_agent_posts_a_system_message_instead_of_nothing(seeded, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("model down")
        yield

    monkeypatch.setattr(runner, "run_agent_stream", boom)
    agent_runner.run_for_message(GROUP_CHAT, ALBERTO, "@SeatAll hello")
    last = history(__import__("uuid").UUID(GROUP_CHAT))[-1]
    assert (last.sender_type, last.text) == ("system", agent_runner.SORRY)


# ── The agent reads the chat it is not addressed in ───────────────────────────
BESTE = str(sid("user", "beste"))


def test_the_agent_is_shown_what_was_said_since_its_last_reply_but_answers_only_when_mentioned(client, agent_calls):
    post(client, GROUP_CHAT, "@SeatAll find us a table")                     # a reply follows
    post(client, GROUP_CHAT, "I can only do lunch tomorrow", user=BESTE)       # not addressed to the agent
    post(client, GROUP_CHAT, "my number is 402-999-9999")
    assert len(agent_calls) == 1                                               # nothing ran for the two plain messages

    post(client, GROUP_CHAT, "@SeatAll book it")
    assert len(agent_calls) == 2
    assert agent_calls[1]["background"] == [(BESTE, "I can only do lunch tomorrow"), (ALBERTO, "my number is 402-999-9999")]
    assert agent_calls[1]["message"] == "@SeatAll book it"                    # the raw message is what gets confirmed against

    post(client, GROUP_CHAT, "@SeatAll thanks")
    assert agent_calls[2]["background"] == []                                  # already seen: shown once


def test_the_agents_own_chat_has_no_background(client, agent_calls):
    post(client, ASSISTANT, "hello there")
    assert agent_calls[0]["background"] == []


def test_the_model_sees_the_context_and_who_said_it():
    from app.agents.runner import _with_background
    out = _with_background("[Anu · u1] @SeatAll book it", [("u2", "my number is 402-999-9999")], "no-such-group")
    assert out.index("402-999-9999") < out.index("@SeatAll book it")
    assert "NOT addressed to you" in out and "[Addressed to you now]" in out
    assert _with_background("[Anu · u1] hi", [], "no-such-group") == "[Anu · u1] hi"


# ── Answering a question the agent asked, without a mention ──────────────────
@pytest.fixture
def scripted_agent(seeded, monkeypatch):
    """The agent replies from a list (one reply per run) so a test decides what it asks."""
    replies, calls = [], []

    def fake(user_id, thread, message, tz=None, shared=False, persist=True, plan_id=None, background=None):
        calls.append({"user": user_id, "message": message, "background": background})
        yield "result", {"type": "result", "reply": replies.pop(0) if replies else "ok.", "places": []}

    monkeypatch.setattr(runner, "run_agent_stream", fake)
    return replies, calls


def test_the_person_the_agent_asked_can_answer_without_mentioning_it(client, scripted_agent):
    replies, calls = scripted_agent
    replies += ["What's your phone number?", "Thanks, booking it."]
    post(client, GROUP_CHAT, "@SeatAll book the table")
    post(client, GROUP_CHAT, "402-999-9999")                            # no mention: the answer to the question
    assert [c["message"] for c in calls] == ["@SeatAll book the table", "402-999-9999"]
    last = history(__import__("uuid").UUID(GROUP_CHAT))[-1]
    assert (last.sender_type, last.text) == ("agent", "Thanks, booking it.")

    post(client, GROUP_CHAT, "great")                                   # the last reply was not a question
    assert len(calls) == 2


def test_a_plain_yes_reaches_the_agent_when_a_proposal_waits_for_it(client, scripted_agent):
    """test_001 (batch 4b run): "I'll move it to Sunday at 6:30 PM; everyone confirms again" asks for a yes without a
    question mark, so the organizer's plain "yes" was skipped as chatter and nothing moved."""
    from datetime import datetime, timedelta, timezone
    from app.db.models import PendingAction, Plan
    from app.persistence.plans import record_participants
    replies, calls = scripted_agent
    replies += ["I'll move it to Sunday at 6:30 PM. Everyone will be asked to confirm again."]
    record_participants(GROUP_CHAT, ALBERTO, None, [ALBERTO])
    post(client, GROUP_CHAT, "@SeatAll move it to Sunday at 6:30pm")
    post(client, GROUP_CHAT, "ok")                                          # no proposal waiting: not an answer
    assert len(calls) == 1
    replies += ["I'll move it to Sunday at 6:30 PM. Everyone will be asked to confirm again."]
    post(client, GROUP_CHAT, "@SeatAll move it to Sunday at 6:30pm")
    with session_scope() as s:
        plan = s.scalar(select(Plan).where(Plan.thread_id == GROUP_CHAT))
        now = datetime.now(timezone.utc)
        s.add(PendingAction(plan_id=plan.id, user_id=__import__("uuid").UUID(ALBERTO), kind="reschedule",
                            params={"start": "x"}, summary="Move the plan", created_at=now, expires_at=now + timedelta(minutes=10)))
    post(client, GROUP_CHAT, "yes")
    assert [c["message"] for c in calls][-1] == "yes"


def test_somebody_else_answering_does_not_run_the_agent(client, scripted_agent):
    replies, calls = scripted_agent
    replies += ["What's your phone number?"]
    post(client, GROUP_CHAT, "@SeatAll book the table")
    post(client, GROUP_CHAT, "I think it's 312-555-0100", user=BESTE)    # not the person the agent asked
    assert len(calls) == 1


def test_only_the_first_plain_message_counts_and_an_old_question_expires(client, scripted_agent):
    replies, calls = scripted_agent
    replies += ["Which time do you prefer?", "Which one then?"]
    post(client, GROUP_CHAT, "@SeatAll find a table")
    post(client, GROUP_CHAT, "chatting with Beste about something else")   # the first plain message is taken as the answer
    assert len(calls) == 2
    post(client, GROUP_CHAT, "and another thing")                          # Alberto already answered; this is a fresh question's answer
    assert len(calls) == 3                                                 # (the second reply also asked a question)

    replies += ["Anything else?"]
    post(client, GROUP_CHAT, "@SeatAll one more")
    with session_scope() as s:                                             # the question is now 30 minutes old
        from datetime import datetime, timedelta, timezone
        last = s.scalars(select(Message).where(Message.sender_type == "agent").order_by(Message.id.desc())).first()
        last.created_at = datetime.now(timezone.utc) - timedelta(minutes=30)
    post(client, GROUP_CHAT, "sorry, just seeing this")
    assert len(calls) == 4


def test_a_reply_is_linked_to_the_message_it_answers_and_the_agents_own_chat_is_unchanged(client, scripted_agent):
    replies, calls = scripted_agent
    replies += ["Who is coming?"]
    sent = post(client, GROUP_CHAT, "@SeatAll plan dinner").json()["message"]
    reply = history(__import__("uuid").UUID(GROUP_CHAT))[-1]
    assert reply.sender_type == "agent" and reply.reply_to_id == sent["id"]

    replies += ["Which day?"]
    post(client, ASSISTANT, "hello")
    post(client, ASSISTANT, "tomorrow")
    assert len(calls) == 3                                                  # it answers every message there, as before


@pytest.mark.parametrize("text, asks", [
    ("What's your phone number?", True),
    ("I still need your phone number to book the reservation.", True),
    ("Please provide your mobile number.", True),
    ("Shall I go ahead and book this", True),
    ("Please explicitly say \"yes\" or \"confirm\" if you'd like me to go ahead.", True),
    ("Great, Basil Leaf Cafe is booked. Code SA-123456.", False),
    ("Thanks, booking it.", False),
    ("You are both free Monday from 5 to 10 PM.", False),
    ("", False),
])
def test_what_counts_as_the_agent_asking_for_something(text, asks):
    assert agent_runner.asks_something(text) is asks
