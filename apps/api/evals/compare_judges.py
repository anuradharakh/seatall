"""Compare the AI judges metric by metric on the same agent replies.

    cd apps/api
    python3 evals/compare_judges.py                                   # Gemini vs Qwen vs Claude
    python3 evals/compare_judges.py gemini=iteration2 qwen=iteration2_qwen claude=iteration2_claude

Reads evals/judge_scores/<name>.json (written by evals/judge_score.py), keeps only the replies that EVERY judge scored for a metric,
and prints one table per metric: how many replies, each judge's mean, how far apart the judges are (bias), how often two judges agree
within 0.2, and how well they rank replies the same way (Pearson r). Also writes evals/judge_scores/comparison.md (git-ignored).

DeepEval metrics: help (GEval), rules (GEval), ground (GEval). Ragas metric: ragas (Faithfulness).
"""
import json
import statistics as st
import sys
from itertools import combinations
from pathlib import Path

OUT = Path(__file__).resolve().parent / "judge_scores"
LIBRARY = {"help": "DeepEval", "rules": "DeepEval", "ground": "DeepEval", "ragas": "Ragas"}
LABEL = {"help": "Helpful", "rules": "Follows rules", "ground": "Grounded in data", "ragas": "Faithfulness"}


def load(name: str) -> dict:
    rows = json.load(open(OUT / f"{name}.json"))["turns"]
    return {(r["scenario"], r["step"]): r["scores"] for r in rows}


def score(scores: dict, metric: str):
    v = scores.get(metric)
    return v.get("score") if isinstance(v, dict) else None


def pearson(xs, ys):
    try:
        return st.correlation(xs, ys)
    except st.StatisticsError:                                  # one side is constant
        return float("nan")


def main() -> int:
    pairs = [a.split("=") for a in sys.argv[1:]] or [["gemini", "iteration2"], ["qwen", "iteration2_qwen"], ["claude", "iteration2_claude"]]
    judges = {n: load(f) for n, f in pairs}
    names = list(judges)
    lines = []
    for metric in ("help", "rules", "ground", "ragas"):
        own = {n: [score(s, metric) for s in judges[n].values() if score(s, metric) is not None] for n in names}
        keys = [k for k in judges[names[0]] if all(k in judges[n] and score(judges[n][k], metric) is not None for n in names)]
        lines.append(f"\n### {LABEL[metric]} ({LIBRARY[metric]})\n")
        lines.append("| Judge | Replies it scored | Mean (its own replies) | Replies all judges scored | Mean (those) |")
        lines.append("|---|---|---|---|---|")
        for n in names:
            common = [score(judges[n][k], metric) for k in keys]
            lines.append(f"| {n} | {len(own[n])} | {st.mean(own[n]):.2f} | {len(keys)} | {st.mean(common):.2f} |" if own[n] and common
                         else f"| {n} | {len(own[n])} | - | {len(keys)} | - |")
        if len(keys) >= 2:
            lines.append("\n| Pair | Bias (first minus second) | Agree within 0.2 | Correlation |")
            lines.append("|---|---|---|---|")
            for a, b in combinations(names, 2):
                xs = [score(judges[a][k], metric) for k in keys]
                ys = [score(judges[b][k], metric) for k in keys]
                lines.append(f"| {a} vs {b} | {st.mean(x - y for x, y in zip(xs, ys)):+.2f} | "
                             f"{sum(abs(x - y) <= 0.2 for x, y in zip(xs, ys)) / len(keys):.0%} | {pearson(xs, ys):.2f} |")
        else:
            lines.append("\n(not enough replies scored by every judge to compare)")
    text = "\n".join(lines)
    print(text)
    (OUT / "comparison.md").write_text("# Judge comparison, metric by metric\n" + text + "\n", encoding="utf-8")
    print("\nwritten to", OUT / "comparison.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
