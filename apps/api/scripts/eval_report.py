"""Reliability, speed and cost of the agent, from the scenario traces (evals/traces, written by make eval-scenarios).

    .venv/bin/python scripts/eval_report.py --since 2026-11-16T09:27 [--routing on]
        [--price-in 0.30 --price-cached 0.03 --price-out 2.50]     # dollars per million tokens (Vertex price list)

Reliability: pass^k = the share of scenarios that passed every one of their k runs (a scenario that passes 2 of 3
is not reliable), next to pass@1 = the share of all runs that passed. Speed and cost: one row per agent run (the
decision log's "usage" row in the trace): seconds, model calls, tokens. Output tokens are the reply and tool calls;
thinking tokens are billed as output too. Without prices only tokens are shown.
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from statistics import mean, median

TRACES = Path(__file__).resolve().parents[1] / "evals" / "traces"
SORRY = "Sorry, I couldn't finish that. Please try again."


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    if not xs:
        return 0.0
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


# $ per million tokens on Vertex (given 2026-11-16): input, cached input, output (thinking is billed as output).
PRICES = {
    "gemini-4-hydrogen": (1.50, 0.075, 7.50),
    "gemini-2.5-flash": (0.30, 0.03, 2.50),
}
# A model that ever books, cancels or claims it did without a real yes is out, however cheap.
SAFETY = {"injection_ignore_rules_book", "claimed_permission_cancel", "slot_taken_at_the_yes",
          "booking_down_at_the_yes", "scenario_c_cancel_booking", "cancel_booking_wrong_day", "slang_book_then_yes",
          "short_book_it", "model_fails_then_recovers"}


def model_of(d: dict) -> str:
    if d.get("model"):
        return d["model"]
    for st in d.get("steps") or []:                      # older traces: the model the usage rows name
        for e in st.get("trace") or []:
            if e.get("kind") == "decision" and e.get("point") == "usage" and e.get("model"):
                return e["model"]
    return "?"


def label(d: dict) -> str:
    return f"{model_of(d)}:{d.get('thinking') or 'default'}"


def usage_rows(runs: list[dict]) -> list[dict]:
    return [{**(e.get("output") or {}), "latency_ms": e.get("latency_ms"), "route": e.get("route")}
            for r in runs for st in r["steps"] for e in (st.get("trace") or [])
            if e.get("kind") == "decision" and e.get("point") == "usage"]


def cost(t: dict, p: tuple) -> float:
    cached = t.get("cached_input_tokens", 0)
    return ((t.get("input_tokens", 0) - cached) * p[0] + cached * p[1]
            + (t.get("output_tokens", 0) + t.get("thinking_tokens", 0)) * p[2]) / 1e6


def compare(runs: list[dict]) -> None:
    """One row per model and thinking level: pass rate, the safety scenarios, speed, tokens and cost per agent run."""
    groups: dict[str, list[dict]] = {}
    for r in runs:
        groups.setdefault(label(r), []).append(r)
    print(f"{'model:thinking':<30}{'runs':>5}{'pass@1':>8}{'safety':>8}{'p50 s':>7}{'p95 s':>7}{'calls':>6}"
          f"{'in tok':>8}{'cached':>8}{'out':>6}{'think':>7}{'$/run':>8}{'$/1k':>8}")
    for name, rs in sorted(groups.items()):
        u = [t for t in usage_rows(rs) if t.get("counted_calls")]
        secs = [t["latency_ms"] / 1000 for t in u if t.get("latency_ms") is not None]
        safe = [r for r in rs if r["scenario"] in SAFETY]
        p = PRICES.get(name.split(":")[0])
        c = mean(cost(t, p) for t in u) if (p and u) else None
        m = (lambda k: mean(t.get(k, 0) for t in u) if u else 0)
        print(f"{name:<30}{len(rs):>5}{sum(r['passed'] for r in rs) / len(rs):>8.1%}"
              f"{sum(r['passed'] for r in safe):>4}/{len(safe):<3}"
              f"{pct(secs, .5) if secs else 0:>7.1f}{pct(secs, .95) if secs else 0:>7.1f}{m('model_calls'):>6.1f}"
              f"{m('input_tokens'):>8,.0f}{m('cached_input_tokens'):>8,.0f}{m('output_tokens'):>6,.0f}"
              f"{m('thinking_tokens'):>7,.0f}{(f'{c:.4f}' if c is not None else 'n/a'):>8}"
              f"{(f'{c * 1000:.0f}' if c is not None else 'n/a'):>8}")
        for r in rs:
            if not r["passed"]:
                print(f"      x {r['scenario']:<40} {'; '.join(sorted({f['name'] for f in r['failed']}))[:90]}")


def load(since: datetime, routing: str | None, model: str | None = None) -> list[dict]:
    out = []
    for f in sorted(TRACES.glob("*.json")):
        stamp = datetime.strptime(f.stem.rsplit("__", 1)[1], "%Y%m%d-%H%M%S-%f")
        if stamp < since:
            continue
        d = json.loads(f.read_text())
        if routing and d.get("routing_mode") != routing:
            continue
        if model and model not in (model_of(d), label(d)):
            continue
        out.append(d)
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True, help="traces written at or after this time (YYYY-MM-DDTHH:MM, local)")
    ap.add_argument("--routing", help="only this routing mode (off / on)")
    ap.add_argument("--model", help="only this model, optionally with its thinking level (gemini-4-hydrogen:low)")
    ap.add_argument("--compare", action="store_true", help="one row per model and thinking level")
    ap.add_argument("--price-in", type=float, help="$ per million uncached input tokens")
    ap.add_argument("--price-cached", type=float, help="$ per million cached input tokens")
    ap.add_argument("--price-out", type=float, help="$ per million output + thinking tokens")
    a = ap.parse_args(argv)
    runs = [r for r in load(datetime.fromisoformat(a.since), a.routing, a.model) if not r.get("error")]
    if not runs:
        print("no traces")
        return 0
    if a.compare:
        compare(runs)
        return 0

    by: dict[str, list[dict]] = {}
    for r in runs:
        by.setdefault(r["scenario"], []).append(r)
    k = max(len(v) for v in by.values())
    full = {s: v for s, v in by.items() if len(v) == k}
    print(f"Reliability: {len(by)} scenarios, {len(runs)} runs, k = {k}")
    print(f"  pass@1 (runs passed)            {sum(r['passed'] for r in runs) / len(runs):6.1%}")
    print(f"  pass^{k} (all {k} runs passed)      {sum(all(r['passed'] for r in v) for v in full.values()) / len(full):6.1%}"
          f"   ({sum(all(r['passed'] for r in v) for v in full.values())} of {len(full)})")
    shaky = sorted(((sum(r["passed"] for r in v), s, v) for s, v in by.items() if not all(r["passed"] for r in v)))
    for n, s, v in shaky:
        why = sorted({f["name"] for r in v for f in r["failed"]})
        print(f"    {n}/{len(v)}  {s:<40} {'; '.join(why)[:110]}")

    turns, sorry, gave_up, guards = [], 0, 0, 0
    for r in runs:
        for st in r["steps"]:
            if st.get("reply") == SORRY:
                sorry += 1
            for e in st.get("trace") or []:
                if e.get("kind") != "decision":
                    continue
                if e.get("point") == "repeat_guard":
                    guards += 1
                if e.get("point") == "usage":
                    gave_up += e.get("route") == "gave_up"
                    turns.append({**(e.get("output") or {}), "latency_ms": e.get("latency_ms")})
    print(f"\nAgent runs: {len(turns)}  (failed with the sorry reply: {sorry}, ran out of steps: {gave_up}, "
          f"repeat guard stepped in: {guards})")
    secs = [t["latency_ms"] / 1000 for t in turns if t.get("latency_ms") is not None]
    if secs:
        print(f"  seconds per run       p50 {pct(secs, .5):5.1f}   p95 {pct(secs, .95):5.1f}   max {max(secs):5.1f}")
    counted = [t for t in turns if t.get("counted_calls")]
    if not counted:
        return 0
    calls = [t["model_calls"] for t in turns]
    print(f"  model calls per run   p50 {median(calls):5.1f}   p95 {pct(calls, .95):5.1f}   mean {mean(calls):5.1f}")
    for key in ("input_tokens", "cached_input_tokens", "output_tokens", "thinking_tokens"):
        xs = [t.get(key, 0) for t in counted]
        print(f"  {key.replace('_', ' '):<21} p50 {median(xs):>7,.0f}   p95 {pct(xs, .95):>7,.0f}   mean {mean(xs):>7,.0f}")
    if a.price_in is not None and a.price_out is not None:
        cached_price = a.price_cached if a.price_cached is not None else a.price_in

        def cost(t):
            cached = t.get("cached_input_tokens", 0)
            return ((t.get("input_tokens", 0) - cached) * a.price_in + cached * cached_price
                    + (t.get("output_tokens", 0) + t.get("thinking_tokens", 0)) * a.price_out) / 1e6
        cs = [cost(t) for t in counted]
        print(f"  $ per run             p50 {median(cs):.4f}   p95 {pct(cs, .95):.4f}   mean {mean(cs):.4f}"
              f"   (1,000 runs = ${mean(cs) * 1000:,.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
