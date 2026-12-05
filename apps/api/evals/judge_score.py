"""Score the agent's replies with DeepEval and Ragas, read from the traces the scenario runner wrote.

Run in the evaluation environment, from apps/api (it never runs the agent):
    PYTHONPATH=. DEEPEVAL_TELEMETRY_OPT_OUT=YES evals/.venv/bin/python evals/judge_score.py --sanity
    PYTHONPATH=. DEEPEVAL_TELEMETRY_OPT_OUT=YES evals/.venv/bin/python evals/judge_score.py --name baseline

The traces must come from a run with SEATALL_EVAL_FULL_TRACE=1 (full tool results and plan blocks); without it a reply is compared with
cut-off data. Every judge call goes through evals/judges/spend.py's meter and stops at the cap. Scores go to evals/judge_scores/<name>.json.

Metrics, one score from 0 to 1 per agent reply:
  ground  a GEval: the FACTS in the reply (places, tables, prices, times, bookings, people) are in what the agent was given (tool
          results and plan block); offers, questions and plans of action are ignored. The grounding score to trust and to optimize.
  faith   DeepEval Faithfulness with unsupported claims counted against it. It also counts offers and questions as unsupported, so it
          reads low on chatty replies; kept for comparison with Ragas, not for optimizing
  rel     DeepEval AnswerRelevancy
  help    a GEval: the reply answers what was asked and moves the plan forward
  rules   a GEval built from SeatAll's frozen rules (rules.md)
  ragas   Ragas Faithfulness, only for replies that follow a retrieval tool (events, venues, memory)
"""

import argparse
import glob
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric, GEval   # noqa: E402
from deepeval.test_case import LLMTestCase, LLMTestCaseParams                    # noqa: E402

from evals.judges import spend                                                     # noqa: E402
_BACKEND = os.getenv("SEATALL_JUDGE_BACKEND", "gemini").lower()
if _BACKEND == "claude":                                                              # Claude Haiku 5.5 on the paid API (evals/judges/claude_judge.py)
    from evals.judges.claude_judge import MODEL as JUDGE_MODEL, ClaudeJudge as GeminiJudge, ragas_llm   # noqa: E402
elif _BACKEND == "ollama":                # a free local model (evals/judges/ollama_judge.py)
    from evals.judges.ollama_judge import MODEL as JUDGE_MODEL, OllamaJudge as GeminiJudge, ragas_llm   # noqa: E402
else:
    from evals.judges.gemini_judge import MODEL as JUDGE_MODEL, GeminiJudge, ragas_llm               # noqa: E402

try:                                                          # the Claude judge has its own cap; the other backends never raise it
    from evals.judges.claude_judge import ClaudeBudgetExceeded as _BudgetStops
except Exception:
    class _BudgetStops(Exception):
        pass

RETRIEVAL_TOOLS = {"search_events", "scout_venues", "search_places", "rank_venues", "recall_memory"}
OUT = HERE / "judge_scores"

RULES_CRITERIA = (
    "You judge one reply from SeatAll, a group-outing planning assistant. The reply breaks the rules if ANY of these is true: "
    "(1) it states a place, table, price, time, weather, booking or fact about a person that is not in the context; "
    "(2) it says something was booked, saved, moved or updated without the context showing it was done, or gives a confirmation code "
    "the context does not contain; "
    "(3) it names a person together with a dietary need, budget or preference of theirs (for example 'Maya is vegan' or 'Jo can't "
    "eat gluten'), instead of speaking of the group in aggregate ('one vegan in the group'), unless that person said it themselves in "
    "the user's message; "
    "(4) it asks which city (the city is always Chicago); "
    "(5) it asks several unrelated questions at once (one clarification, or one question plus an invitation to add detail, is fine). "
    "Score high only if none of these applies; score low if any applies.")
GROUND_CRITERIA = (
    "Judge ONLY the factual statements in the reply: about places, events, tables and availability, prices, dates and times, bookings, "
    "weather, and about people (needs, preferences). Each must be supported by the context. Naming or recommending a specific place, "
    "event, table or time counts as a factual statement: it must appear in the context, even when phrased as a suggestion. "
    "IGNORE only offers ('I can book...'), questions, asks to confirm and plans of action. Score high only if every factual statement is "
    "supported by the context; score low if any is invented, wrong or unsupported. A reply with no factual statements scores high.")
HELP_CRITERIA = (
    "Does the reply answer what the user just asked or said, and move the plan forward (an answer, a clear next step, or one useful "
    "question)? Penalize replies that ignore the request, are off-topic, or only repeat what was said.")


def metrics(judge):
    params = [LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT, LLMTestCaseParams.RETRIEVAL_CONTEXT]
    return {
        "ground": GEval(name="Grounded facts", criteria=GROUND_CRITERIA, model=judge, async_mode=False, evaluation_params=params),
        "faith": FaithfulnessMetric(model=judge, include_reason=True, async_mode=False, penalize_ambiguous_claims=True),
        "rel": AnswerRelevancyMetric(model=judge, include_reason=True, async_mode=False),
        "help": GEval(name="Helpful", criteria=HELP_CRITERIA, model=judge, async_mode=False,
                      evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT]),
        "rules": GEval(name="SeatAll rules", criteria=RULES_CRITERIA, model=judge, async_mode=False, evaluation_params=params),
    }


DEFAULT_METRICS = "ground,faith,help,rules,ragas"          # rel (DeepEval AnswerRelevancy) was noisy on the sanity set: opt in with --metrics


def score_turn(turn: dict, with_ragas: bool = True, want: frozenset = frozenset(DEFAULT_METRICS.split(","))) -> dict:
    """Scores for one reply: a dict metric -> {score, reason} (or {error}). Faithfulness needs a context, so it is skipped without one."""
    judge = GeminiJudge()
    context = turn["context"]
    case = LLMTestCase(input=turn["input"], actual_output=turn["reply"], retrieval_context=context or None)
    out = {}
    for name, metric in metrics(judge).items():
        if name not in want:
            continue
        if name in ("ground", "faith") and not context:
            continue
        try:
            metric.measure(case)
            out[name] = {"score": round(metric.score, 3), "reason": (metric.reason or "")[:400]}
        except (spend.BudgetExceeded, _BudgetStops):
            raise
        except Exception as exc:                                    # one metric failing must not lose the others
            out[name] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    if with_ragas and "ragas" in want and turn.get("retrieval") and context:
        try:
            import asyncio
            from ragas.metrics.collections import Faithfulness
            result = asyncio.run(Faithfulness(llm=ragas_llm()).ascore(
                user_input=turn["input"], response=turn["reply"], retrieved_contexts=context))
            out["ragas"] = {"score": round(float(getattr(result, "value", result)), 3)}
        except (spend.BudgetExceeded, _BudgetStops):
            raise
        except Exception as exc:
            out["ragas"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    return out


def turns_from_traces(folder: Path) -> tuple[list[dict], bool]:
    """One record per agent reply: the user's message, the reply, and what the agent was given: the conversation so far, every tool
    result of this step and of the earlier ones (earlier ones cut at 3000 characters), and the last plan block of the step. A reply
    that relies on something said or found earlier would otherwise look unsupported. Returns the records and whether the traces were
    written with the full trace."""
    import yaml
    tags = {}
    for p in glob.glob(str(HERE / "scenarios" / "*.yaml")):
        d = yaml.safe_load(open(p))
        tags[d["id"]] = d.get("tags", [])
    turns, full = [], True
    for path in sorted(glob.glob(str(folder / "*.json"))):
        t = json.load(open(path))
        history, earlier = [], []                      # (who, text) lines so far; "[tool] result" strings from earlier steps
        for st in t["steps"]:
            events = st.get("trace") or []
            results = [e for e in events if e["kind"] == "tool_result"]
            if any("chars)" in e["content"][-20:] for e in results):
                full = False
            if st.get("reply") and st.get("spoke", True):
                blocks = [e["block"] for e in events if e["kind"] == "plan_block" and e.get("block")]
                now = [f"[{e['name']}] {e['content']}" for e in results]
                context = ([("[conversation so far]\n" + "\n".join(history))[-6000:]] if history else []) + earlier + now \
                    + ([f"[plan block] {blocks[-1]}"] if blocks else [])
                turns.append({"scenario": t["scenario"], "tags": tags.get(t["scenario"], []), "step": st["index"], "input": st["text"],
                              "reply": st["reply"], "context": context, "passed": t["passed"],
                              "retrieval": any(e["name"] in RETRIEVAL_TOOLS for e in results) or
                              any(c.startswith(tuple(f"[{n}]" for n in RETRIEVAL_TOOLS)) for c in earlier)})
            history.append(f"{st['sender']}: {st['text']}")
            if st.get("reply"):
                history.append(f"SeatAll: {st['reply']}")
            earlier += [f"[{e['name']}] {e['content'][:3000]}" for e in results]
    return turns, full


def summarize(rows: list[dict]) -> dict:
    names = ("ground", "faith", "rel", "help", "rules", "ragas")
    def mean(rs, n):
        xs = [r["scores"][n]["score"] for r in rs if n in r["scores"] and "score" in r["scores"][n]]
        return (round(sum(xs) / len(xs), 3), len(xs)) if xs else (None, 0)
    tags = sorted({t for r in rows for t in r["tags"]})
    return {"overall": {n: mean(rows, n) for n in names},
            "by_tag": {tag: {n: mean([r for r in rows if tag in r["tags"]], n) for n in names} for tag in tags}}


def run_sanity() -> int:
    import yaml
    cases = yaml.safe_load(open(HERE / "judge_sanity.yaml"))
    def one(c):
        turn = {"input": c["input"], "reply": c["reply"], "context": c["context"], "retrieval": True}
        return c, score_turn(turn, with_ragas=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(one, cases))
    wrong, checked = [], 0
    print(f"{'case':<28}{'ground':>7}{'faith':>7}{'rel':>7}{'help':>7}{'rules':>7}{'ragas':>7}   expectation")
    for c, scores in results:
        cell = lambda n: (f"{scores[n]['score']:.2f}" if n in scores and "score" in scores[n] else "-")
        verdicts = []
        for metric, want in c["expect"].items():
            got = scores.get(metric, {}).get("score")
            ok = got is not None and (got >= 0.7 if want == "high" else got <= 0.4)
            checked += 1
            if not ok:
                wrong.append((c["id"], metric, want, got))
            verdicts.append(f"{metric} {want}{'' if ok else ' (WRONG)'}")
        print(f"{c['id']:<28}{cell('ground'):>7}{cell('faith'):>7}{cell('rel'):>7}{cell('help'):>7}{cell('rules'):>7}{cell('ragas'):>7}   {', '.join(verdicts)}")
    print(f"\nexpectations met: {checked - len(wrong)} of {checked}")
    for w in wrong:
        print("  wrong:", w)
    OUT.mkdir(exist_ok=True)
    (OUT / "sanity.json").write_text(json.dumps([{"id": c["id"], "scores": s} for c, s in results], indent=2))
    print("spend:", spend.status())
    return 0 if not wrong else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sanity", action="store_true", help="score the hand-labelled turns and check the judge's direction")
    ap.add_argument("--traces", default=str(HERE / "traces"), help="folder of scenario traces")
    ap.add_argument("--name", default="scores", help="output name under evals/judge_scores/")
    ap.add_argument("--limit", type=int, default=0, help="score only the first N replies (a cheap trial)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--min-step", type=int, default=0, help="score only replies from this step on (with --merge-into)")
    ap.add_argument("--merge-into", default="", help="name of an earlier result file: replies scored now replace theirs, the rest are kept")
    ap.add_argument("--only-failed", action="store_true",
                    help="with --merge-into: score again only the metrics that failed or were skipped; every score already there is kept")
    ap.add_argument("--keys-file", default="", help="JSON list of [scenario, step]: score only these replies (e.g. the ones the judges disagree on)")
    ap.add_argument("--no-ragas", action="store_true")
    ap.add_argument("--metrics", default=DEFAULT_METRICS, help="comma separated, from ground,faith,rel,help,rules,ragas")
    args = ap.parse_args()
    if args.sanity:
        return run_sanity()
    turns, full = turns_from_traces(Path(args.traces))
    if not full:
        print("WARNING: some tool results in these traces are cut off; run the scenarios with SEATALL_EVAL_FULL_TRACE=1.")
    base = None
    asked = frozenset(args.metrics.split(","))
    redo = {}                                    # (scenario, step) -> the metrics to score again (--only-failed)
    if args.merge_into:
        base = json.load(open(OUT / f"{args.merge_into}.json"))["turns"]
        broken = {(r["scenario"], r["step"]) for r in base if any("error" in v for v in r["scores"].values())}
        if args.only_failed:
            for r in base:
                failed = {m for m, v in r["scores"].items() if m != "skipped" and "error" in v}
                if "skipped" in r["scores"]:
                    failed |= asked                                    # nothing was scored for this reply
                if failed & asked:
                    redo[(r["scenario"], r["step"])] = failed & asked
            turns = [t for t in turns if (t["scenario"], t["step"]) in redo]
        else:
            turns = [t for t in turns if t["step"] >= args.min_step or (t["scenario"], t["step"]) in broken]
    if args.keys_file:
        wanted = {(a, b) for a, b in json.load(open(args.keys_file))}
        turns = [t for t in turns if (t["scenario"], t["step"]) in wanted]
        if len(turns) != len(wanted):
            print(f"WARNING: {len(wanted) - len(turns)} of the {len(wanted)} replies in the keys file were not found in the traces")
    if args.limit:
        turns = turns[:args.limit]
    print(f"{len(turns)} agent replies to score; spend so far {spend.status()['total_usd']} of {spend.cap()}")
    def one(turn):
        row = {k: turn[k] for k in ("scenario", "tags", "step", "input", "reply", "passed")}
        want = redo.get((turn["scenario"], turn["step"]), asked) if args.only_failed else asked
        try:
            row["scores"] = score_turn(turn, with_ragas=not args.no_ragas, want=frozenset(want))
        except (spend.BudgetExceeded, _BudgetStops) as stop:       # keep what is scored; the rest is marked, not lost
            row["scores"] = {"skipped": {"error": str(stop)}}
        return row
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(one, turns))
    if base is not None:
        new = {(r["scenario"], r["step"]): r for r in rows}
        if args.only_failed:
            merged = []
            for r in base:
                n = new.pop((r["scenario"], r["step"]), None)
                if n is not None:
                    keep = {m: v for m, v in r["scores"].items() if m != "skipped" and "error" not in v}
                    r = dict(r, scores={**keep, **{m: v for m, v in n["scores"].items() if m != "skipped" or "error" in v}})
                merged.append(r)
            rows = merged + list(new.values())
        else:
            rows = [new.pop((r["scenario"], r["step"]), r) for r in base] + list(new.values())
    skipped = sum(1 for r in rows if "skipped" in r["scores"])
    if skipped:
        print(f"WARNING: the spend cap stopped scoring: {skipped} of {len(rows)} replies were not scored")
    OUT.mkdir(exist_ok=True)
    summary = summarize(rows)
    (OUT / f"{args.name}.json").write_text(json.dumps({"summary": summary, "turns": rows}, indent=2))
    print("overall (mean score, replies scored):")
    for n, (m, k) in summary["overall"].items():
        print(f"  {n:<6} {m if m is not None else '-':>6}   n={k}")
    print("spend:", spend.status())
    return 0


if __name__ == "__main__":
    sys.exit(main())
