"""A Gemini judge on Vertex for DeepEval and Ragas (both default to OpenAI; no OpenAI key is used here).

The judge is a different model from the agent on purpose (the agent is gemini-4-hydrogen; a judge from the same model tends to
prefer its own style). SEATALL_JUDGE_MODEL / SEATALL_JUDGE_LOCATION change it. Credentials are the same Google login the agent uses.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")          # apps/api/.env: only the project id is read from it

from deepeval.models import DeepEvalBaseLLM          # noqa: E402
from google import genai                              # noqa: E402
from google.genai import types                        # noqa: E402

from evals.judges import spend                        # noqa: E402

MODEL = os.getenv("SEATALL_JUDGE_MODEL", "gemini-2.5-flash")
LOCATION = os.getenv("SEATALL_JUDGE_LOCATION", "us-central1")
spend.install()


def client() -> genai.Client:
    return genai.Client(vertexai=True, project=os.environ["GCP_PROJECT_ID"], location=LOCATION)


class GeminiJudge(DeepEvalBaseLLM):
    """DeepEval's judge: with a schema it returns that pydantic object, without one the text."""

    def __init__(self, model: str = MODEL):
        self._model = model
        super().__init__(model)

    def load_model(self):
        return client()

    def generate(self, prompt: str, schema=None):
        config = types.GenerateContentConfig(temperature=0)
        if schema is not None:
            config = types.GenerateContentConfig(temperature=0, response_mime_type="application/json", response_schema=schema)
        response = self.model.models.generate_content(model=self._model, contents=prompt, config=config)   # self.model: the client kept by DeepEval
        return schema.model_validate_json(response.text) if schema is not None else response.text

    async def a_generate(self, prompt: str, schema=None):
        return self.generate(prompt, schema)

    def get_model_name(self) -> str:
        return self._model


def ragas_llm():
    """Ragas 0.4's judge: google-genai through instructor (Ragas's Gemini route without LiteLLM)."""
    from ragas.llms import llm_factory
    return llm_factory(MODEL, provider="google", client=client())
