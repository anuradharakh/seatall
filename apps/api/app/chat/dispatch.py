"""What happens after someone posts in a chat: the one decision the chat API makes in the background and the agent
scenarios play in the foreground (scripts/scenario_runner.py), so the two can't drift apart.

In order: an @SeatAll reply to a waiting "Plan it again" line gets the line as context; a yes to SeatAll's plan offer
or "Plan it again" starts it (whoever says yes organizes), unless the speaker has a summary of their own waiting for
their yes (a booking, a cancel, a move): their yes goes to that. A tagged message, any message in the private chat,
the answer to a question SeatAll just asked this person, or their yes to a summary of theirs still waiting runs the
agent; anything else in a group or plan chat asks the speak gate (which may offer to start a plan). Returns
(function, args) to call, and whether the message answered SeatAll's question (for the shadow reply classifier), or
(None, …) when nothing runs.
"""

from app.chat import again, agent_runner, gate, offer
from app.memory import moods


def next_step(conversation_id: str, user_id: str, message: dict, kind: str, user_timezone: str | None,
              mood_note: str | None = None):
    text, mid, tagged = message["text"], message["id"], message["mentions_agent"]
    again_waiting = again.pending(conversation_id) if kind == "group" else None
    if again_waiting and agent_runner.waiting_for_yes(conversation_id, user_id):
        # this person has a summary of their own waiting (a booking, a cancel, a move): their "yes" is for that, not
        # for an older "Plan it again" line or plan offer (a booking's yes started a new plan instead)
        again_waiting = None
    if again_waiting and tagged:
        # "@SeatAll yes but Friday" to "Last time you did …": the agent is told what it offered
        return (agent_runner.run_for_message,
                (conversation_id, user_id, again.with_context(text, again_waiting), user_timezone, mid)), False
    waiting = again_waiting or (offer.pending(conversation_id) if kind == "group" and not tagged else None)
    if waiting and waiting is not again_waiting and agent_runner.waiting_for_yes(conversation_id, user_id):
        waiting = None
    if waiting and offer.says_yes(text, waiting, user_id):
        return (offer.accept, (conversation_id, user_id, waiting, user_timezone, mid)), False
    answers = kind != "assistant" and not tagged and (agent_runner.answers_agent_question(conversation_id, user_id, mid, text)
                                                      or agent_runner.yes_to_waiting(conversation_id, user_id, text))
    if agent_runner.should_run(kind, tagged) or answers:
        # a request from their saved mood: the agent also gets the words typed with it (not posted anywhere)
        return (agent_runner.run_for_message,
                (conversation_id, user_id, moods.with_note(text, mood_note), user_timezone, mid)), answers
    if kind in ("group", "plan"):
        # not tagged and not an answer: Jev decides, live, whether it was meant for SeatAll (app/chat/gate.py)
        return (gate.gate_then_run, (conversation_id, user_id, text, user_timezone, mid)), False
    return (None, ()), False
