"""Reply classifier in SHADOW mode: would a model judge "is this plain message an answer to the agent's question?"
better than the regex does?

The regex (agent_runner.asks_something) stays authoritative: it alone decides whether the agent runs. When a
shadow backend is switched on, every plain group message that *could* be an answer (the agent's latest message
is waiting on this person: agent_runner.question_to) is also given to the backend in the background, and both
verdicts are logged (decisions point "reply_classifier", route shadow_agree / shadow_disagree). The eval phase
reads those rows to decide whether a model is worth it. Nothing here can change what the agent does.

    SEATALL_REPLY_CLASSIFIER = off (default) | regex | gemini | jev
    SEATALL_REPLY_CLASSIFIER_MODEL = gemini-2.5-flash-lite (for gemini)
    JEV_API (key), SEATALL_JEV_MODEL = jev-1.13.0 (for jev)

`is_affirmative` (booking confirmations) is deliberately NOT part of this: it is a safety guard and stays
deterministic.
"""

import logging
import os
from dataclasses import dataclass
from typing import Protocol

from app.agents import decisions
from app.chat.agent_runner import MAX_ANSWER_CHARS, asks_something, question_to

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Verdict:
    answers: bool                 # the message answers the agent's question
    confidence: float | None      # the backend's own figure (an LLM's is NOT calibrated; tune on labelled data)
    model: str


class Classifier(Protocol):
    def classify(self, question: str, reply: str) -> Verdict: ...


class RegexClassifier:
    """Today's rule, as a backend (a regex-vs-regex run checks the plumbing: every row should agree)."""

    def classify(self, question: str, reply: str) -> Verdict:
        return Verdict(asks_something(question) and len(reply) <= MAX_ANSWER_CHARS, None, "regex")


PROMPT = """In a group chat, the assistant SeatAll sent this message to one person:

SeatAll: {question}

That person then wrote (without mentioning SeatAll):

{reply}

Is their message a reply to SeatAll (answering its question or request, or confirming or refusing what it
offered)? Or is it something else, such as chatting with friends or a new topic? If SeatAll's message asked
nothing, it is not a reply."""


class GeminiClassifier:
    """Gemini (Flash-Lite by default) with structured output, on the same Vertex setup as the agent."""

    def __init__(self):
        from langchain.chat_models import init_chat_model
        from pydantic import BaseModel, Field

        class Judgement(BaseModel):
            answers: bool = Field(description="True if the message replies to SeatAll")
            confidence: float = Field(ge=0, le=1, description="How sure, 0 to 1")

        self.model = os.getenv("SEATALL_REPLY_CLASSIFIER_MODEL", "gemini-2.5-flash-lite")
        self._llm = init_chat_model(model=self.model, model_provider="google_vertexai", temperature=0,
                                    project=os.getenv("GCP_PROJECT_ID"),
                                    location=os.getenv("GCP_LOCATION", "us-central1")).with_structured_output(Judgement)

    def classify(self, question: str, reply: str) -> Verdict:
        out = self._llm.invoke(PROMPT.format(question=question, reply=reply))
        return Verdict(out.answers, out.confidence, self.model)


JEV_QUESTION = ("Did the person reply to SeatAll: answering its question or request, or confirming or refusing what "
                "it offered? Chatting with friends or starting a new topic is not a reply, and if SeatAll's message "
                "asked nothing, it is not a reply.")


class JevClassifier:
    """TypeSafe AI's Jev (a hosted classifier, `typesafe-sdk`): one yes/no (Noul) question, answered with a
    probability. The project must not depend on it: without JEV_API it refuses at construction (shadow mode stays
    off), and the SDK is imported only here. The model is pinned (`jev-latest` moves) for comparable evals."""

    def __init__(self):
        key = os.getenv("JEV_API")
        if not key:
            raise NotImplementedError("Jev needs JEV_API")
        from typesafe_sdk import Noul, TypeSafeClient
        self.model = os.getenv("SEATALL_JEV_MODEL", "jev-1.13.0")
        self._client = TypeSafeClient(api_key=key, model=self.model, timeout=5.0)
        self._questions = {"answers": Noul(instructions=JEV_QUESTION)}

    def classify(self, question: str, reply: str) -> Verdict:
        out = self._client.system_one(state={"seatall_said": question, "person_replied": reply}, questions=self._questions)
        p = out.answers["answers"].noul           # probability that it is a reply
        answers = p >= 0.5
        return Verdict(answers, round(p if answers else 1 - p, 3), out.model)


BACKENDS = {"regex": RegexClassifier, "gemini": GeminiClassifier, "jev": JevClassifier}
_backend: Classifier | None = None


def shadow_backend() -> Classifier | None:
    """The configured shadow backend, or None when shadow mode is off (built once per process)."""
    global _backend
    name = os.getenv("SEATALL_REPLY_CLASSIFIER", "off").lower()
    if name not in BACKENDS:
        return None
    if _backend is None or not isinstance(_backend, BACKENDS[name]):
        try:
            _backend = BACKENDS[name]()
        except Exception:                     # e.g. Jev without a key: shadow mode stays off, the chat goes on
            log.warning("reply classifier %r unavailable; shadow mode off", name, exc_info=True)
            return None
    return _backend


def shadow(conversation_id: str, user_id: str, message_id: int | None, text: str, regex_answers: bool,
           backend: Classifier | None = None) -> dict | None:
    """Judge one plain message with the shadow backend and log it next to the regex verdict. Never raises and
    never changes anything; returns the logged output (None when the message could not be an answer at all)."""
    try:
        question = question_to(conversation_id, user_id, message_id)
        if question is None:
            return None                       # nobody was waiting on this person: not a candidate for either
        backend = backend or shadow_backend()
        if backend is None:
            return None
        with decisions.timed() as t:
            verdict = backend.classify(question, text)
        output = {"regex": regex_answers, "shadow": verdict.answers, "agree": regex_answers == verdict.answers}
        decisions.log_decision("reply_classifier", conversation_id=conversation_id, user_id=user_id,
                               input_summary=f"SeatAll: {question[:240]} | reply: {text[:240]}", output=output,
                               confidence=verdict.confidence, route="shadow_agree" if output["agree"] else "shadow_disagree",
                               latency_ms=t["ms"], model=verdict.model)
        return output
    except Exception:
        log.warning("shadow reply classifier failed (conversation=%s)", conversation_id, exc_info=True)
        return None
