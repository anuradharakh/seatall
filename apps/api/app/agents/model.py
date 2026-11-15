# app/agents/model.py
# The one place that says which Gemini model SeatAll talks to and where: the agent, the trigger nudges, the
# offer's short idea and memory consolidation all build their model here.
#
# gemini-4-hydrogen is served only on Vertex AI's global endpoint (us-central1 answers 404), so the chat model has
# its own GEMINI_LOCATION; GCP_LOCATION stays the region for embeddings and the rest of GCP.

import os

DEFAULT_MODEL = "gemini-4-hydrogen"
DEFAULT_LOCATION = "global"


def model_name() -> str:
    return os.getenv("GEMINI_MODEL", DEFAULT_MODEL)


def build_llm(temperature: float = 0.3):
    from langchain.chat_models import init_chat_model
    return init_chat_model(
        model=model_name(),
        model_provider="google_vertexai",
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GEMINI_LOCATION", DEFAULT_LOCATION),
        temperature=temperature,
        # a Gemini call that never answers used to hang the run (and the person's message) for hours: give up after
        # this long and retry twice; a run that still fails ends with "Sorry, I couldn't finish that"
        timeout=float(os.getenv("SEATALL_LLM_TIMEOUT_SECONDS", "60")),
        max_retries=int(os.getenv("SEATALL_LLM_RETRIES", "2")),
    )


def text_of(msg) -> str:
    """The text of a model reply. Newer Gemini models answer with a list of content parts (text plus a thought
    signature) instead of a plain string."""
    c = getattr(msg, "content", msg)
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type", "text") == "text")
    return str(c or "")
