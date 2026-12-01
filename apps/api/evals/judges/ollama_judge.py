"""A local open-weight judge through Ollama for DeepEval and Ragas: free to run, nothing leaves the Mac.

Select it with SEATALL_JUDGE_BACKEND=ollama (default backend is Gemini on Vertex). SEATALL_OLLAMA_MODEL picks the model
(default qwen3.8:27b-q4_K_M, Apache 2.0, a different model family from the Gemini agent). Thinking is switched off and the context is
set explicitly: Ollama's default context is far shorter than the judge's prompts, which would silently cut them.
"""

import json
import os

import requests
from deepeval.models import DeepEvalBaseLLM

MODEL = os.getenv("SEATALL_OLLAMA_MODEL", "qwen3.8:27b-q4_K_M")
HOST = os.getenv("OLLAMA_HOST_URL", "http://localhost:11434")
NUM_CTX = int(os.getenv("SEATALL_OLLAMA_CTX", "32768"))


def _chat(prompt: str, schema=None) -> str:
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}], "stream": False, "think": False,
            "options": {"temperature": 0, "num_ctx": NUM_CTX}}
    if schema is not None:
        body["format"] = schema.model_json_schema()
    r = requests.post(f"{HOST}/api/chat", json=body, timeout=1800)
    r.raise_for_status()
    return r.json()["message"]["content"]


class OllamaJudge(DeepEvalBaseLLM):
    """DeepEval's judge on a local model: with a schema it returns that pydantic object (one retry on invalid JSON)."""

    def __init__(self, model: str = MODEL):
        self._model = model
        super().__init__(model)

    def load_model(self):
        return None

    def generate(self, prompt: str, schema=None):
        text = _chat(prompt, schema)
        if schema is None:
            return text
        try:
            return schema.model_validate_json(text)
        except Exception:
            return schema.model_validate_json(_chat(prompt + "\n\nAnswer with valid JSON only.", schema))

    async def a_generate(self, prompt: str, schema=None):
        return self.generate(prompt, schema)

    def get_model_name(self) -> str:
        return self._model


def ragas_llm():
    """Ragas 0.4's judge on Ollama's OpenAI-compatible endpoint, structured output through instructor."""
    from openai import OpenAI
    from ragas.llms import llm_factory
    client = OpenAI(base_url=f"{HOST}/v1", api_key="ollama")
    # reasoning_effort "none" switches Qwen's thinking off on this endpoint (about 8 times faster per call; /api/chat uses think=false)
    return llm_factory(MODEL, provider="openai", client=client, temperature=0, reasoning_effort="none")
