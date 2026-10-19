"""How much the agent reads on every model call, per kind of outing (S24b2).

    .venv/bin/python scripts/prompt_sizes.py

The system prompt (identity, time context, rules, tools, strategy and the outing's sections) plus the definitions
of the tools bound to the model. The plan block and the chat itself come on top and vary per plan, so they are
left out. Tokens are an ESTIMATE (characters / 4); `scripts/usage_report.py` has Gemini's real counts per run.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_core.utils.function_calling import convert_to_openai_tool  # noqa: E402

from app.agents import prompt  # noqa: E402
from app.agents.tools import tools_for  # noqa: E402

VARIANTS = {
    "today (no routing)": None,
    "food & drinks": {"sections": ["food_drinks"], "line": "Outing: Bar (Food & Drinks, 0.91)."},
    "things to do": {"sections": ["things_to_do"], "restaurants": "search",
                     "line": "Outing: Activity Venue (Things to Do, 0.95)."},
    "at home": {"sections": ["hangouts"], "restaurants": "none",
                "line": "Outing: Games (At Home, 0.97).\n- Where: at someone's home."},
    "at home + occasion": {"sections": ["hangouts", "celebrations"], "restaurants": "none",
                           "line": "Outing: Games (At Home, 0.97).\n- Occasion: Birthday (Celebrate someone)."},
}


def sizes(routing: dict | None) -> dict:
    tools = tools_for(routing)
    system = prompt.build_system_prompt("America/Chicago", "America/Chicago", "", routing)
    schemas = json.dumps([convert_to_openai_tool(t) for t in tools])
    return {"prompt_words": len(system.split()), "tool_words": len(schemas.split()), "tools": len(tools),
            "approx_tokens": (len(system) + len(schemas)) // 4}


def main() -> int:
    print(f"{'outing':<22}{'prompt words':>14}{'tools':>7}{'tool words':>12}{'total words':>13}{'~tokens':>9}")
    for name, routing in VARIANTS.items():
        s = sizes(routing)
        print(f"{name:<22}{s['prompt_words']:>14}{s['tools']:>7}{s['tool_words']:>12}"
              f"{s['prompt_words'] + s['tool_words']:>13}{s['approx_tokens']:>9}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
