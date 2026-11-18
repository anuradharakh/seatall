# app/agents/model.py
# The one place that says which Gemini model SeatAll talks to and where: the agent, the trigger nudges, the
# offer's short idea and memory consolidation all build their model here.
#
# gemini-4-hydrogen is served only on Vertex AI's global endpoint (us-central1 answers 404), so the chat model has
# its own GEMINI_LOCATION; GCP_LOCATION stays the region for embeddings and the rest of GCP.
#
# GEMINI_THINKING (low / medium / high, default low; "default" = the model's own) sets how much the model reasons
# before it answers. Low since 2026-11-16: on the 67 agent scenarios Hydrogen low passed 66 (all 9 safety ones) at a
# median 4.7 s a turn, against 8.6 s at the model's own level (Beste: the replies were too slow). LangChain's
# ChatVertexAI only passes a token budget, so _ThinkingVertexAI adds the level, which Vertex reads only on its v1 API.

import os

DEFAULT_MODEL = "gemini-4-hydrogen"
DEFAULT_LOCATION = "global"


def model_name() -> str:
    return os.getenv("GEMINI_MODEL", DEFAULT_MODEL)


LEVELS = ("low", "medium", "high")
DEFAULT_THINKING = "low"


def thinking_level() -> str | None:
    """The reasoning level sent to Gemini, or None for the model's own ("default")."""
    level = (os.getenv("GEMINI_THINKING") or DEFAULT_THINKING).strip().lower()
    if level == "default":
        return None
    if level not in LEVELS:
        raise ValueError(f"GEMINI_THINKING must be one of {', '.join(LEVELS)} or default, not {level!r}")
    return level


def _vertex_class():
    from langchain_google_vertexai import ChatVertexAI

    class _ThinkingVertexAI(ChatVertexAI):
        thinking_level: str | None = None

        def _prepare_params(self, stop=None, stream=False, **kwargs):
            params = super()._prepare_params(stop=stop, stream=stream, **kwargs)
            if self.thinking_level and self.endpoint_version == "v1":
                params.setdefault("thinking_config", {})["thinking_level"] = self.thinking_level.upper()
            return params

        def _prepare_request_gemini(self, *args, **kwargs):
            # LangChain's v1 request drops each tool call's thought signature, and Gemini then refuses the next call
            # ("Function call is missing a thought_signature"): copy them over from the v1beta1 request.
            request = super()._prepare_request_gemini(*args, **kwargs)
            beta = self.model_copy(update={"endpoint_version": "v1beta1"})
            beta_request = ChatVertexAI._prepare_request_gemini(beta, *args, **kwargs)
            for content, beta_content in zip(request.contents, beta_request.contents):
                for part, beta_part in zip(content.parts, beta_content.parts):
                    if beta_part.thought_signature:
                        part.thought_signature = beta_part.thought_signature
            return request

    return _ThinkingVertexAI


def build_llm(temperature: float = 0.3):
    level = thinking_level()
    if level:
        return _vertex_class()(
            model=model_name(), project=os.getenv("GCP_PROJECT_ID"),
            location=os.getenv("GEMINI_LOCATION", DEFAULT_LOCATION), temperature=temperature,
            timeout=float(os.getenv("SEATALL_LLM_TIMEOUT_SECONDS", "60")),
            max_retries=int(os.getenv("SEATALL_LLM_RETRIES", "2")),
            thinking_level=level, endpoint_version="v1")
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
