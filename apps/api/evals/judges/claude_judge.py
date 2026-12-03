"""A Claude judge (Haiku 5.5) for DeepEval and Ragas, with its own spend cap.

Select it with SEATALL_JUDGE_BACKEND=claude. Needs ANTHROPIC_API_KEY (in the environment, or as ANTHROPIC_API_KEY in apps/api/.env; the
value is never printed). A different model family from the Gemini agent and the Gemini and Qwen judges.

SEATALL_CLAUDE_MODEL (default claude-haiku-5-5), SEATALL_CLAUDE_EFFORT (low | medium | high | xhigh | max, default max: Haiku 5.5's
default is medium), SEATALL_CLAUDE_BUDGET_USD (default 3). Haiku 5.5 rejects non-default temperature, so none is sent; thinking is on
(adaptive) and its tokens are billed as output, which the meter counts. Prices are dollars per million tokens for prompts under 100K tokens.
"""

import json
import os
import threading
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

import anthropic                              # noqa: E402
from deepeval.models import DeepEvalBaseLLM   # noqa: E402

MODEL = os.getenv("SEATALL_CLAUDE_MODEL", "claude-haiku-5-5")
EFFORT = os.getenv("SEATALL_CLAUDE_EFFORT", "max")
PRICE = (0.10, 0.01, 0.50)                    # input, cache read, output; Haiku 5.5, prompts up to 100K tokens (reference cached 2026-11-03)
FILE = Path(__file__).resolve().parents[1] / "judge_scores" / "claude_spend.json"
_lock = threading.Lock()


class ClaudeBudgetExceeded(RuntimeError):
    """The Claude judge reached its own spend cap."""


def cap() -> float:
    return float(os.getenv("SEATALL_CLAUDE_BUDGET_USD", "3"))


def spent() -> float:
    return json.loads(FILE.read_text())["usd"] if FILE.exists() else 0.0


def _add(usage) -> None:
    cost = (((usage.input_tokens or 0) * PRICE[0]) + ((getattr(usage, "cache_read_input_tokens", 0) or 0) * PRICE[1])
            + ((usage.output_tokens or 0) * PRICE[2])) / 1e6
    with _lock:
        d = json.loads(FILE.read_text()) if FILE.exists() else {"usd": 0.0, "calls": 0}
        d["usd"] += cost
        d["calls"] += 1
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(d, indent=2))


def client() -> anthropic.Anthropic:
    key = os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_API_KEY")
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY (or CLAUDE_API_KEY) is not set (environment or apps/api/.env)")
    # the address is pinned: an ANTHROPIC_BASE_URL in the shell (some tools set one) must never receive this key
    return anthropic.Anthropic(api_key=key, base_url="https://api.anthropic.com")


def _strict(schema: dict) -> dict:
    """Structured outputs want every object closed and every property required: patch a pydantic JSON schema to match."""
    if isinstance(schema, dict):
        if schema.get("type") == "object" or "properties" in schema:
            schema["additionalProperties"] = False
            schema["required"] = list(schema.get("properties", {}))
        for v in schema.values():
            _strict(v)
    elif isinstance(schema, list):
        for v in schema:
            _strict(v)
    return schema


def chat(c: anthropic.Anthropic, prompt: str, schema=None) -> str:
    if spent() >= cap():
        raise ClaudeBudgetExceeded(f"Claude spend cap reached: ${spent():.2f} of ${cap():.2f}")
    output_config = {"effort": EFFORT}
    if schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": _strict(schema.model_json_schema())}
    r = c.messages.create(model=MODEL, max_tokens=16000, messages=[{"role": "user", "content": prompt}], output_config=output_config)
    _add(r.usage)
    return next((b.text for b in r.content if b.type == "text"), "")


class ClaudeJudge(DeepEvalBaseLLM):
    """DeepEval's judge on Claude: with a schema it returns that pydantic object."""

    def __init__(self, model: str = MODEL):
        self._model = model
        super().__init__(model)

    def load_model(self):
        return client()

    def generate(self, prompt: str, schema=None):
        text = chat(self.model, prompt, schema)
        return schema.model_validate_json(text) if schema is not None else text

    async def a_generate(self, prompt: str, schema=None):
        return self.generate(prompt, schema)

    def get_model_name(self) -> str:
        return self._model


def ragas_llm():
    """Ragas 0.4's judge: the Anthropic client through instructor (untested on Haiku 5.5: if it fails, run without the ragas metric)."""
    from ragas.llms import llm_factory
    # 14 Ragas calls were cut off at the library's default of 1024 output tokens in the first run
    return llm_factory(MODEL, provider="anthropic", client=client(), max_tokens=4096)
