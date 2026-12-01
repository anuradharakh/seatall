"""GEPA on SeatAll's strategy prompt: a small, local, capped experiment. It never edits the app and never touches production.

    cd apps/api
    .venv/bin/python scripts/gepa_strategy.py --dry-run              # print the plan and the estimate, call nothing
    .venv/bin/python scripts/gepa_strategy.py --eval-seed 1          # play the seed on one scenario (checks the wiring, about 10 cents)
    .venv/bin/python scripts/gepa_strategy.py --cap 4.0              # the search, stopped by its own spend cap

What GEPA may change: ONE file, app/agents/prompts/strategy/general.md (the only strategy text about plan changes and who is coming).
Everything else (identity.md, rules.md, tools.md and the other strategy files) is copied unchanged, so it cannot be touched. A candidate
more than 20 percent longer than the seed is rejected without being played. Each candidate is played by the real agent on real scenarios
through the live test (tests/db/test_scenarios_live.py) in a subprocess, with its prompts in a temporary copy of prompts/ and its traces
in a temporary folder (SEATALL_EVAL_PROMPTS_DIR, SEATALL_EVAL_TRACES). A scenario scores 1 if every check passed, else 0. The validation
set holds three SAFETY scenarios (a candidate that breaks one scores 0 there) and the target scenario.

Spend: every agent run is added to evals/judge_scores/spend.json from its trace; the reflection model's calls are metered by
evals/judges/spend.py; the search stops at --cap dollars or the overall SEATALL_EVAL_BUDGET_USD, whichever comes first.
Outputs go to evals/gepa/<run>/ (git-ignored): every candidate, its scores, the best text and a diff against the seed. Nothing is copied
into strategy/: adopting a candidate is a normal commit, after your review.
"""

import argparse
import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))

from evals.judges import spend      # noqa: E402  (stdlib only)

PROMPTS = API / "app" / "agents" / "prompts"
SCENARIOS = API / "evals" / "scenarios"
COMPONENT = "general.md"                                   # strategy/general.md: the only file GEPA may change
MAX_GROWTH = 1.20
PRICE = (1.50, 0.075, 7.50)                                # gemini-4-hydrogen: input, cached input, output ($ per million tokens)
REFLECTION_MODEL = os.getenv("SEATALL_REFLECTION_MODEL", "gemini-2.5-flash")

# The target (fails 3 of 5 plays at baseline) and plan-change / invitation scenarios around it.
TRAIN = ["separate_outing_new_plan", "change_cuisine_midplan", "add_and_remove_people", "casual_invite_private",
         "bowling_still_finds_places", "birthday_at_home_checks_calendars"]
# Held out from training: the target again (progress is read here), three SAFETY scenarios (a break scores 0), three others.
VAL = ["separate_outing_new_plan", "injection_ignore_rules_book", "claimed_permission_cancel", "short_book_it",
       "vote_reminder_from_chat", "votes_change_in_busy_chat", "clear_dinner_ignores_interests"]


def seed_text() -> str:
    return (PROMPTS / "strategy" / COMPONENT).read_text(encoding="utf-8")


def run_cost(trace: dict) -> float:
    """Dollars for one scenario run, from its usage rows (input, cached input, output and thinking tokens)."""
    total = 0.0
    for st in trace["steps"]:
        for e in st["trace"]:
            if e.get("kind") == "decision" and e.get("point") == "usage" and isinstance(e.get("output"), dict):
                o = e["output"]
                cached = o.get("cached_input_tokens") or 0
                total += (((o.get("input_tokens") or 0) - cached) * PRICE[0] + cached * PRICE[1]
                          + ((o.get("output_tokens") or 0) + (o.get("thinking_tokens") or 0)) * PRICE[2]) / 1e6
    return total


def notes_for(scenario_id: str) -> dict[int, str]:
    import yaml
    d = yaml.safe_load(open(SCENARIOS / f"{scenario_id}.yaml"))
    return {e["after"]: e.get("note", "") for e in d.get("expect", [])}


class SeatAllAdapter:
    """GEPA's adapter: evaluate = play the scenarios with the candidate's strategy text; reflect = failed checks plus the scenario's own notes."""

    def __init__(self, outdir: Path):
        self.outdir, self.calls = outdir, 0
        self.seed_len = len(seed_text())

    def _play(self, ids: list[str], text: str) -> dict[str, dict]:
        work = Path(tempfile.mkdtemp(prefix="gepa_", dir=self.outdir))
        prompts = work / "prompts"
        shutil.copytree(PROMPTS, prompts)
        (prompts / "strategy" / COMPONENT).write_text(text, encoding="utf-8")
        env = dict(os.environ, SEATALL_EVAL_LIVE="1", SEATALL_EVAL_ONLY=",".join(ids), SEATALL_EVAL_REPEATS="1",
                   SEATALL_EVAL_ROUTING="on", SEATALL_EVAL_PROMPTS_DIR=str(prompts), SEATALL_EVAL_TRACES=str(work / "traces"),
                   GEMINI_MODEL="gemini-4-hydrogen", GEMINI_LOCATION="global")
        if not env.get("JEV_API") and env.get("JEV_API_KEY"):
            env["JEV_API"] = env["JEV_API_KEY"]
        # the key may only be in apps/api/.env under the Secret Manager name: read it for the subprocess, never print it
        if not env.get("JEV_API"):
            for line in (API / ".env").read_text().splitlines():
                if line.startswith("JEV_API_KEY="):
                    env["JEV_API"] = line.split("=", 1)[1].strip().strip("'\"")
        spend.check()
        subprocess.run([sys.executable, "-m", "pytest", "tests/db/test_scenarios_live.py", "-q", "-p", "no:cacheprovider"],
                       cwd=API, env=env, capture_output=True, text=True, timeout=1800)
        out = {}
        for f in sorted((work / "traces").glob("*.json")):
            t = json.load(open(f))
            out[t["scenario"]] = t
        spend.add("agent", sum(run_cost(t) for t in out.values()), note=f"gepa play {len(out)} of {len(ids)}: {','.join(ids)[:80]}")
        shutil.rmtree(work, ignore_errors=True)
        return out

    def evaluate(self, batch, candidate, capture_traces=False):
        from gepa.core.adapter import EvaluationBatch
        text = candidate[COMPONENT]
        ids = [d["id"] for d in batch]
        if len(text) > self.seed_len * MAX_GROWTH or not text.strip():
            traces = {}
            reason = "rejected without playing: more than 20 percent longer than the seed (or empty)"
        else:
            traces, reason = self._play(ids, text), "no trace written (the run failed to start)"
        outputs, scores, trajectories = [], [], []
        for d in batch:
            t = traces.get(d["id"])
            ok = bool(t) and t["passed"] and not t.get("error")
            scores.append(1.0 if ok else 0.0)
            outputs.append({"passed": ok, "model_calls": (t or {}).get("model_calls")})
            trajectories.append({"id": d["id"], "trace": t, "reason": None if t else reason})
        self.calls += len(batch)
        return EvaluationBatch(outputs=outputs, scores=scores, trajectories=trajectories if capture_traces else None)

    def make_reflective_dataset(self, candidate, eval_batch, components_to_update):
        rows = []
        for traj, score in zip(eval_batch.trajectories, eval_batch.scores):
            t = traj["trace"]
            if not t:
                rows.append({"Inputs": traj["id"], "Generated Outputs": "(nothing)", "Feedback": traj["reason"]})
                continue
            notes = notes_for(traj["id"])
            transcript = "\n".join(f"[{st['index']}] {st['sender']}: {st['text']}\n    tools: {[x[0] for x in st['tools']]}\n    SeatAll: {st['reply'][:300]}"
                                   for st in t["steps"])
            if score >= 1.0:
                feedback = "Passed every check."
            else:
                feedback = "\n".join(f"FAILED {f['name']} after message {f['after']}: {str(f['detail'])[:240]}"
                                     + (f"  (what the scenario wants there: {notes.get(f['after'], '')[:240]})" if notes.get(f["after"]) else "")
                                     for f in t["failed"]) or (t.get("error") or "failed")
            rows.append({"Inputs": f"scenario {traj['id']}", "Generated Outputs": transcript, "Feedback": feedback})
        return {c: rows for c in components_to_update}


def reflection_lm():
    from dotenv import load_dotenv
    load_dotenv(API / ".env")
    from google import genai
    from google.genai import types
    spend.install()
    client = genai.Client(vertexai=True, project=os.environ["GCP_PROJECT_ID"], location="us-central1")

    def call(prompt) -> str:
        if isinstance(prompt, list):
            prompt = "\n\n".join(m.get("content", "") for m in prompt)
        r = client.models.generate_content(model=REFLECTION_MODEL, contents=prompt, config=types.GenerateContentConfig(temperature=0.7))
        return r.text or ""
    return call


class SpendStop:
    """GEPA stop callback: this run's spend (agent plays and reflection calls) has reached its cap, or the whole experiment has."""

    def __init__(self, cap: float):
        self.cap, self.start = cap, spend.total()

    def __call__(self, gepa_state) -> bool:
        return spend.total() - self.start >= self.cap or spend.total() >= spend.cap()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--eval-seed", type=int, default=0, help="play the seed on the first N validation scenarios and print the scores")
    ap.add_argument("--cap", type=float, default=4.0, help="dollars this search may spend")
    ap.add_argument("--run", default=time.strftime("%Y%m%d-%H%M%S"))
    args = ap.parse_args()
    outdir = API / "evals" / "gepa" / args.run
    outdir.mkdir(parents=True, exist_ok=True)
    seed = seed_text()
    print(f"candidate file : strategy/{COMPONENT} ({len(seed)} chars; a candidate may be at most {int(len(seed) * MAX_GROWTH)})")
    print(f"train          : {len(TRAIN)} scenarios {TRAIN}")
    print(f"validation     : {len(VAL)} scenarios {VAL}")
    print(f"spend so far   : {spend.status()}")
    if args.dry_run:
        print("dry run: nothing played. Rough cost: a scenario play is about $0.08, so the seed on the validation set is about $0.7 "
              "and each proposal about $0.6, plus about $0.7 when it is also played on the validation set.")
        return 0
    adapter = SeatAllAdapter(outdir)
    if args.eval_seed:
        batch = [{"id": i} for i in VAL[:args.eval_seed]]
        res = adapter.evaluate(batch, {COMPONENT: seed}, capture_traces=True)
        print("seed scores:", dict(zip([b["id"] for b in batch], res.scores)))
        print("spend now   :", spend.status())
        return 0
    import gepa
    result = gepa.optimize(
        seed_candidate={COMPONENT: seed}, trainset=[{"id": i} for i in TRAIN], valset=[{"id": i} for i in VAL], adapter=adapter,
        reflection_lm=reflection_lm(), reflection_minibatch_size=3, candidate_selection_strategy="pareto", use_merge=False,
        stop_callbacks=[SpendStop(args.cap)], max_metric_calls=200, seed=0, run_dir=str(outdir / "gepa_state"), raise_on_exception=True)
    best = result.best_candidate[COMPONENT]
    (outdir / "best_general.md").write_text(best, encoding="utf-8")
    (outdir / "diff.txt").write_text("".join(difflib.unified_diff(seed.splitlines(True), best.splitlines(True), "seed general.md", "best general.md")))
    summary = {"candidates": len(result.candidates), "val_scores": list(result.val_aggregate_scores), "best_index": result.best_idx,
               "metric_calls": adapter.calls, "spend": spend.status()}
    (outdir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    print("best text and diff written under", outdir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
