"""What agent runs cost, from the decision log (S24b2): Gemini's own token counts per run, by routing mode.

    .venv/bin/python scripts/usage_report.py [--since 2026-10-19] [--chat <chat id>]

One row per agent run is logged by app/agents/runner.py (point "usage"). Runs whose model reported no counts are
listed but left out of the averages.
"""

import argparse
import sys
from pathlib import Path
from statistics import mean, median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.env import load_env  # noqa: E402


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="only runs on or after this date (YYYY-MM-DD, UTC)")
    ap.add_argument("--chat", help="only runs in this chat")
    args = ap.parse_args(argv)
    load_env()
    from app.agents import decisions

    rows = decisions.decisions(conversation_id=args.chat, point="usage", limit=5000)
    if args.since:
        rows = [r for r in rows if r["created_at"][:10] >= args.since]
    if not rows:
        print("no agent runs logged yet")
        return 0
    by_mode: dict[str, list[dict]] = {}
    for r in rows:
        by_mode.setdefault(r["output"].get("routing_mode", "?"), []).append(r)
    print(f"{'routing':<10}{'runs':>6}{'counted':>9}{'model calls/run':>17}{'input tok/run':>15}{'median':>9}"
          f"{'output tok/run':>16}{'thinking/run':>14}{'total tok/run':>15}{'seconds/run':>13}")
    for m, rs in sorted(by_mode.items()):
        counted = [r for r in rs if r["output"].get("counted_calls")]
        inp = [r["output"]["input_tokens"] for r in counted]
        print(f"{m:<10}{len(rs):>6}{len(counted):>9}{mean(r['output']['model_calls'] for r in rs):>17.1f}"
              f"{(mean(inp) if inp else 0):>15.0f}{(median(inp) if inp else 0):>9.0f}"
              f"{(mean(r['output']['output_tokens'] for r in counted) if counted else 0):>16.0f}"
              f"{(mean(r['output'].get('thinking_tokens', 0) for r in counted) if counted else 0):>14.0f}"
              f"{(mean(r['output'].get('total_tokens', 0) for r in counted) if counted else 0):>15.0f}"
              f"{mean((r.get('latency_ms') or 0) for r in rs) / 1000:>13.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
