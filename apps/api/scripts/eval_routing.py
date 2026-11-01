"""Measure outing routing on the labelled set (S24c): evals/routing_cases.jsonl through real Jev.

    make eval-routing                         # every case, 3 repeats
    make eval-routing ARGS="--repeats 1 --only occasion,home --json /tmp/out.json"
    make eval-routing ARGS="--blind /tmp/to_label.csv"   # the messages without answers, for a teammate to label

Each case has the message (and optionally the recent chat, the plan's activity so far and the headcount) and the
answers SeatAll should act on: What (an activity key, a category's "any_*", mixed / unclear / not_planning), Where
(out / home / not_said) and the Occasion (a key or "none"). A list means any of them is right (a genuinely ambiguous
message). The answers are scored on routing's FACTS (what the agent would be told), not on Jev's raw pick, and the
restaurant level (full / search / none) that follows from them is scored too, since that is what changes behaviour.

Jev varies on borderline messages, so every case runs several times. The report: accuracy per question and for the
restaurant level, how stable the answers are across repeats, accuracy per tag, calibration (when Jev is 0.7 sure, is
it right about 70% of the time?), latency, and the mistakes. Needs JEV_API; costs one Jev call per case per repeat.
"""

import argparse
import csv
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CASES = Path(__file__).resolve().parents[1] / "evals" / "routing_cases.jsonl"
WHERE = ("out", "home", "not_said")
SPECIAL = ("mixed", "unclear", "not_planning")
BUCKETS = ((0.0, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01))


def load_cases(path: Path = CASES) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _options(value) -> list:
    return value if isinstance(value, list) else [value]


def validate(cases: list[dict]) -> list[str]:
    """Every problem in the label set: unknown labels, duplicate ids, missing fields. Empty when it is fine."""
    from app.registry import outings
    whats = set(outings.load()) | set(outings.unspecified()) | set(SPECIAL)
    errors, seen = [], set()
    for c in cases:
        cid = c.get("id", "?")
        if cid in seen:
            errors.append(f"{cid}: duplicate id")
        seen.add(cid)
        if not (c.get("message") or "").strip():
            errors.append(f"{cid}: no message")
        exp = c.get("expect") or {}
        for w in _options(exp.get("what")):
            if w not in whats:
                errors.append(f"{cid}: unknown what {w!r}")
        for w in _options(exp.get("where")):
            if w not in WHERE:
                errors.append(f"{cid}: unknown where {w!r}")
        for o in _options(exp.get("occasion")):
            if o not in outings.occasions():
                errors.append(f"{cid}: unknown occasion {o!r}")
        if c.get("plan_so_far") and c["plan_so_far"] not in outings.load():
            errors.append(f"{cid}: unknown plan_so_far {c['plan_so_far']!r}")
        if not isinstance(c.get("tags", []), list) or not isinstance(c.get("recent", []), list):
            errors.append(f"{cid}: tags and recent must be lists")
    return errors


def expected_levels(case: dict) -> set[str]:
    """The restaurant levels the expected answers lead to (by routing.restaurant_level's rule)."""
    from app.registry import outings
    out = set()
    before = outings.lookup(case.get("plan_so_far"))
    for what in _options(case["expect"]["what"]):
        if what == "not_planning" and case.get("plan_so_far"):
            what = case["plan_so_far"]                  # chatter keeps the plan's activity
        o = outings.lookup(what)
        changed = o is not None and before is not None and o.category != before.category
        for where in _options(case["expect"]["where"]):
            if o is None or changed:                    # a change of category keeps everything: the plan is in flux
                out.add("full")                         # mixed / unclear / chatter with no plan / a change
            elif where == "home":
                out.add("none")
            else:
                out.add("full" if o.category == "Food & Drinks" else "search")
    return out


def score(case: dict, decision) -> dict:
    """One case, one Jev answer: what routing's facts say, and whether each part is right."""
    from app.agents import routing
    f = routing.facts(decision, case.get("plan_so_far"), False, 0, None, None, case.get("people"))
    what = f.current.key if f.current is not None and f.status in ("clear", "kept", "changed", "flip_flop") else f.status
    occasion = f.occasion.key if f.occasion else "none"
    level = routing.restaurant_level(f, has_venues=False)
    exp = case["expect"]
    ok = {"what": what in _options(exp["what"]), "where": f.where in _options(exp["where"]),
          "occasion": occasion in _options(exp["occasion"]), "level": level in expected_levels(case)}
    ok["all"] = ok["what"] and ok["where"] and ok["occasion"]
    special = decision.label in SPECIAL or decision.category is None
    confidence = decision.probability if special else decision.category_probability
    return {"what": what, "where": f.where, "occasion": occasion, "level": level, "status": f.status, "ok": ok,
            "confidence": confidence, "jev": f"{decision.label} {decision.probability}", "ms": decision.latency_ms}


def run(cases: list[dict], repeats: int) -> dict:
    from app.agents import routing
    from app.chat.reply_classifier import JevClassifier
    from app.registry import outings
    jev = JevClassifier()
    results = defaultdict(list)
    for r in range(repeats):
        for c in cases:
            prev = outings.lookup(c.get("plan_so_far"))
            d = routing.classify(c["message"], c.get("recent", []), prev.name if prev else None, jev)
            results[c["id"]].append(score(c, d))
        print(f"  repeat {r + 1}/{repeats} done", file=sys.stderr, flush=True)
    return results


def _pct(n: float, d: int) -> str:
    return f"{100 * n / d:5.1f}%" if d else "    -"


def report(cases: list[dict], results: dict) -> str:
    lines = []
    runs = [s for c in cases for s in results[c["id"]]]
    n = len(runs)
    stable = sum(1 for c in cases if len({(s["what"], s["where"], s["occasion"]) for s in results[c["id"]]}) == 1)
    lines.append(f"{len(cases)} cases x {n // max(len(cases), 1)} repeats = {n} Jev calls\n")
    lines.append(f"{'':<18}{'accuracy':>9}")
    for part, name in (("what", "What"), ("where", "Where"), ("occasion", "Occasion"), ("all", "All three"),
                       ("level", "Restaurant level")):
        lines.append(f"{name:<18}{_pct(sum(s['ok'][part] for s in runs), n):>9}")
    lines.append(f"{'Stable':<18}{_pct(stable, len(cases)):>9}   (same three answers in every repeat)\n")

    by_tag = defaultdict(list)
    for c in cases:
        for t in c.get("tags", []) or ["untagged"]:
            by_tag[t].extend(results[c["id"]])
    lines.append(f"{'tag':<14}{'cases':>6}{'all three':>11}{'level':>8}")
    for t, rs in sorted(by_tag.items(), key=lambda kv: -len(kv[1])):
        k = len({c["id"] for c in cases if t in c.get("tags", [])})
        lines.append(f"{t:<14}{k:>6}{_pct(sum(s['ok']['all'] for s in rs), len(rs)):>11}{_pct(sum(s['ok']['level'] for s in rs), len(rs)):>8}")

    lines.append(f"\nCalibration (What): Jev's confidence vs how often it was right")
    lines.append(f"{'confidence':<12}{'answers':>8}{'right':>8}")
    for lo, hi in BUCKETS:
        b = [s for s in runs if s["confidence"] is not None and lo <= s["confidence"] < hi]
        label = f"< {hi:.1f}" if lo == 0 else (f"{lo:.1f}-{hi:.1f}" if hi <= 1 else f"{lo:.1f}-1.0")
        lines.append(f"{label:<12}{len(b):>8}{_pct(sum(s['ok']['what'] for s in b), len(b)):>8}")

    ms = sorted(s["ms"] for s in runs if s["ms"] is not None)
    if ms:
        lines.append(f"\nLatency: median {statistics.median(ms):.0f} ms, p95 {ms[int(0.95 * (len(ms) - 1))]} ms")

    lines.append("\nMistakes (wrong in at least one repeat):")
    for c in cases:
        rs = results[c["id"]]
        wrong = [s for s in rs if not (s["ok"]["all"] and s["ok"]["level"])]
        if not wrong:
            continue
        got = Counter((s["what"], s["where"], s["occasion"], s["level"]) for s in wrong).most_common(1)[0][0]
        e = c["expect"]
        lines.append(f"  {c['id']} {len(wrong)}/{len(rs)}  {c['message'][:52]!r}\n"
                     f"       expected {e['what']} | {e['where']} | {e['occasion']} | {sorted(expected_levels(c))}"
                     f"\n       got      {got[0]} | {got[1]} | {got[2]} | {got[3]}   (jev {wrong[0]['jev']})")
    return "\n".join(lines)


def export_blind(cases: list[dict], path: str) -> None:
    """The messages without the answers, for a teammate to label (then compare with ours)."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "message", "recent chat", "plan so far", "people", "what", "where", "occasion"])
        for c in cases:
            w.writerow([c["id"], c["message"], " / ".join(c.get("recent", [])), c.get("plan_so_far", ""),
                        c.get("people", ""), "", "", ""])


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--only", help="comma-separated tags")
    ap.add_argument("--json", help="write every answer to this file")
    ap.add_argument("--blind", help="write the messages without answers to this CSV and stop")
    args = ap.parse_args(argv)
    from app.env import load_env
    load_env()
    cases = load_cases()
    errors = validate(cases)
    if errors:
        print("The label set has problems:\n  " + "\n  ".join(errors))
        return 1
    if args.only:
        tags = set(args.only.split(","))
        cases = [c for c in cases if tags & set(c.get("tags", []))]
    if args.blind:
        export_blind(cases, args.blind)
        print(f"wrote {len(cases)} messages to {args.blind}")
        return 0
    results = run(cases, args.repeats)
    print(report(cases, results))
    if args.json:
        Path(args.json).write_text(json.dumps({c["id"]: {"case": c, "runs": results[c["id"]]} for c in cases},
                                              indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
