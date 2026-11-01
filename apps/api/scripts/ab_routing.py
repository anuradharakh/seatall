"""A/B: the same scripted chats with routing off and on, through the real agent (Gemini) and real Jev (S24b2).

    .venv/bin/python scripts/ab_routing.py OUT.json [--repeats 2] [--only home,show]

Each scenario is one to three messages from Beste in a fresh private chat (its own plan). For every run it records
Gemini's token counts (the decision log's "usage" rows), the tools the agent called and its replies, so the two
modes can be compared side by side. It writes to the DEV database (plans named ab-...); `make reset-demo` clears
them. Costs real Gemini calls: about 40 runs for the default scenarios and 2 repeats.
"""

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.env import load_env  # noqa: E402

SCENARIOS = {
    "food": ["Find a casual dinner spot for me and Anu on Friday at 7, somewhere in the West Loop."],
    "home": ["Game night at mine on Saturday with Anu and Minhae, can you help me organise it?"],
    "potluck": ["Potluck at my place on Sunday with Anu, Minhae and Alberto. Who should bring what?"],
    "show": ["A comedy show on Friday night with Anu?"],
    "bowling": ["Bowling on Saturday afternoon with Anu and Minhae."],
    "mixed": ["Dinner and then a comedy show on Friday with Anu."],
    "switch": ["Game night at mine on Saturday with Anu.", "Actually, let's go bowling instead."],
    "birthday": ["It's Minhae's birthday next Friday. Let's do something at my place with Anu and Minhae."],
}


def _turn(user_id: str, chat: str, message: str) -> dict:
    from app.agents import decisions, runner
    before = len(decisions.decisions(conversation_id=chat, point="usage"))
    result, started = {}, time.monotonic()
    for event, payload in runner.run_agent_stream(user_id, chat, message, "America/Chicago", persist=False):
        if event == "result":
            result = payload
    key = result.get("plan_id") or chat
    calls = [c["name"] for m in runner._messages(key)
             if m.__class__.__name__ == "AIMessage" for c in (getattr(m, "tool_calls", None) or [])]
    usage = decisions.decisions(conversation_id=chat, point="usage")[before:]
    return {"message": message, "reply": result.get("reply", ""), "seconds": round(time.monotonic() - started, 1),
            "usage": usage[-1]["output"] if usage else {}, "tool_calls_so_far": calls}


def run(name: str, mode: str, repeat: int, user_id: str) -> dict:
    os.environ["SEATALL_ROUTING"] = mode
    chat = f"ab-{name}-{mode}-{repeat}-{uuid.uuid4().hex[:6]}"
    turns, seen = [], 0
    for message in SCENARIOS[name]:
        t = _turn(user_id, chat, message)
        t["tools_this_turn"], seen = t["tool_calls_so_far"][seen:], len(t["tool_calls_so_far"])
        del t["tool_calls_so_far"]
        turns.append(t)
        if mode == "on":
            from app.agents import decisions
            r = decisions.decisions(conversation_id=chat, point="routing")
            t["routing"] = {k: r[-1]["output"].get(k) for k in ("label", "where", "occasion", "sections", "restaurants")} | \
                           {"status": r[-1]["route"]} if r else None
    return {"scenario": name, "mode": mode, "repeat": repeat, "chat": chat, "turns": turns,
            "input_tokens": sum(t["usage"].get("input_tokens", 0) for t in turns),
            "total_tokens": sum(t["usage"].get("total_tokens", 0) for t in turns),
            "model_calls": sum(t["usage"].get("model_calls", 0) for t in turns)}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--only", help="comma-separated scenario names")
    args = ap.parse_args(argv)
    load_env()
    from scripts.seed import sid
    beste = str(sid("user", "beste"))
    names = args.only.split(",") if args.only else list(SCENARIOS)
    results = []
    for repeat in range(1, args.repeats + 1):
        for name in names:
            for mode in ("off", "on"):
                r = run(name, mode, repeat, beste)
                results.append(r)
                print(f"{name:<9} {mode:<4} #{repeat}  input {r['input_tokens']:>7}  total {r['total_tokens']:>7}  "
                      f"calls {r['model_calls']:>2}  tools {[t['tools_this_turn'] for t in r['turns']]}", flush=True)
                Path(args.out).write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
