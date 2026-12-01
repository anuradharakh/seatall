"""One spend meter for the evaluation experiment, with a hard cap.

Every Gemini call the judges make (DeepEval and Ragas both end in google-genai's generate_content) goes through `install()`'s wrapper,
which refuses to start a call once the total has reached the cap and adds the cost of each answer to evals/judge_scores/spend.json.
Agent runs are added with `add("agent", usd)` from their traces (scripts/eval_report.py's cost). The cap is SEATALL_EVAL_BUDGET_USD
(default 22, which leaves room to finish inside a 25 dollar limit). Prices are dollars per million tokens: input, cached input, output
(thinking tokens are billed as output).
"""

import json
import os
import threading
from pathlib import Path

PRICES = {"gemini-2.5-flash": (0.30, 0.03, 2.50), "gemini-4-hydrogen": (1.50, 0.075, 7.50)}
FILE = Path(__file__).resolve().parents[1] / "judge_scores" / "spend.json"
_lock = threading.Lock()


class BudgetExceeded(RuntimeError):
    """The experiment reached its spend cap; nothing more is called."""


def cap() -> float:
    return float(os.getenv("SEATALL_EVAL_BUDGET_USD", "22"))


def _load() -> dict:
    return json.loads(FILE.read_text()) if FILE.exists() else {"judge_usd": 0.0, "agent_usd": 0.0, "judge_calls": 0, "notes": []}


def total() -> float:
    d = _load()
    return d["judge_usd"] + d["agent_usd"]


def status() -> dict:
    d = _load()
    return {**{k: round(v, 4) if isinstance(v, float) else v for k, v in d.items() if k != "notes"},
            "total_usd": round(total(), 4), "cap_usd": cap(), "left_usd": round(cap() - total(), 4)}


def add(kind: str, usd: float, calls: int = 0, note: str | None = None) -> None:
    """kind is "judge" or "agent"."""
    with _lock:
        d = _load()
        d[f"{kind}_usd"] = d.get(f"{kind}_usd", 0.0) + usd
        if kind == "judge":
            d["judge_calls"] = d.get("judge_calls", 0) + calls
        if note:
            d.setdefault("notes", []).append(note)
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(d, indent=2))


def check() -> None:
    if total() >= cap():
        raise BudgetExceeded(f"spend cap reached: ${total():.2f} of ${cap():.2f}")


def cost_of(model: str | None, usage) -> float:
    price_in, price_cached, price_out = PRICES.get((model or "").split("/")[-1], PRICES["gemini-2.5-flash"])
    prompt = getattr(usage, "prompt_token_count", 0) or 0
    cached = getattr(usage, "cached_content_token_count", 0) or 0
    out = (getattr(usage, "candidates_token_count", 0) or 0) + (getattr(usage, "thoughts_token_count", 0) or 0)
    return ((prompt - cached) * price_in + cached * price_cached + out * price_out) / 1e6


def install() -> None:
    """Wrap google-genai's generate_content (sync and async) so every judge call is counted and capped. Safe to call twice."""
    from google.genai import models as gm
    if getattr(gm.Models.generate_content, "_metered", False):
        return
    sync_call, async_call = gm.Models.generate_content, gm.AsyncModels.generate_content

    def sync_wrapper(self, *args, **kwargs):
        check()
        response = sync_call(self, *args, **kwargs)
        add("judge", cost_of(kwargs.get("model"), response.usage_metadata), calls=1)
        return response

    async def async_wrapper(self, *args, **kwargs):
        check()
        response = await async_call(self, *args, **kwargs)
        add("judge", cost_of(kwargs.get("model"), response.usage_metadata), calls=1)
        return response

    sync_wrapper._metered = async_wrapper._metered = True
    gm.Models.generate_content, gm.AsyncModels.generate_content = sync_wrapper, async_wrapper
