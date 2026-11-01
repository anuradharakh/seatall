"""Compare model scores with the human ratings (numpy only, no network).

Reads eval/sheets/rating_scores_all.csv and rating_pairs_all.csv (raters stacked, one row each),
plus round 2's eval/sheets/round2/rating_scores_all.csv when it exists,
and eval/results/model_scores.csv (from score_venues). Prints, per board: rater agreement,
Spearman, precision@5 and NDCG against the mean human score, plus hard-negative accuracy.

Run from apps/moonshot_mood_board:
    .venv/bin/python -m eval.compare                # humans + model
    .venv/bin/python -m eval.compare --humans-only  # rater agreement only, no model scores needed
    .venv/bin/python -m eval.compare --subset tune  # only the tuning venues of eval/split.json (or holdout)
"""
import argparse
import csv
import json
from collections import defaultdict
from itertools import combinations

import numpy as np

from src import config

SHEETS = config.EVAL_DIR / "sheets"
SCORE_COLUMNS = ("profile_match", "direct_cosine", "centered_cosine")


def ranks(x) -> np.ndarray:
    """Ranks starting at 1; ties share the average rank."""
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="stable")
    r = np.empty(len(x))
    r[order] = np.arange(1, len(x) + 1)
    for v in np.unique(x):
        m = x == v
        r[m] = r[m].mean()
    return r


def spearman(a, b) -> float:
    ra, rb = ranks(a), ranks(b)
    if ra.std() == 0 or rb.std() == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def precision_at_k(truth, pred, k=5) -> float:
    """Share of the model's top k that are also in the humans' top k."""
    top = lambda s: set(np.argsort(-np.asarray(s, dtype=float), kind="stable")[:k])
    return len(top(truth) & top(pred)) / k


def ndcg(truth, pred) -> float:
    """NDCG over the whole list, using the mean human score as the gain."""
    truth = np.asarray(truth, dtype=float)
    disc = 1.0 / np.log2(np.arange(2, len(truth) + 2))
    dcg = float((truth[np.argsort(-np.asarray(pred, dtype=float), kind="stable")] * disc).sum())
    ideal = float((np.sort(truth)[::-1] * disc).sum())
    return dcg / ideal


def pair_winner(votes):
    """'a' or 'b' when strictly more raters chose it; 'both' votes are abstentions. None if tied or empty."""
    a, b = votes.count("a"), votes.count("b")
    return "a" if a > b else "b" if b > a else None


def load_ratings():
    """{board: {venue: {rater: score}}}"""
    out = defaultdict(lambda: defaultdict(dict))
    for path in (SHEETS / "rating_scores_all.csv", SHEETS / "round2" / "rating_scores_all.csv"):
        if not path.exists():
            continue
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                if r["score_1_to_5"].strip():
                    out[r["board_id"]][r["venue_id"]][r["rater"]] = float(r["score_1_to_5"])
    return out


def split_venues(subset):
    """Venue ids of one part of eval/split.json (round 1 and round 2 together); None means all."""
    if subset == "all":
        return None
    split = json.loads((config.EVAL_DIR / "split.json").read_text())
    return set(split[subset]) | set(split.get("round2", {}).get(subset, []))


def rater_agreement(board_ratings) -> dict:
    """Mean pairwise Spearman between raters on one board's venues."""
    raters = sorted({r for v in board_ratings.values() for r in v})
    venues = sorted(board_ratings)
    pairs = {}
    for r1, r2 in combinations(raters, 2):
        pairs[f"{r1}-{r2}"] = spearman([board_ratings[v][r1] for v in venues], [board_ratings[v][r2] for v in venues])
    return pairs


def load_model():
    """{board: {venue: {column: value}}}"""
    out = defaultdict(lambda: defaultdict(dict))
    with open(config.EVAL_DIR / "results" / "model_scores.csv", newline="") as f:
        for r in csv.DictReader(f):
            for c in SCORE_COLUMNS:
                out[r["board_id"]][r["venue_id"]][c] = float(r[c])
    return out


def hard_negatives(ratings, model):
    """Per pair: the humans' majority winner, and whether each model score agrees with it."""
    order = json.loads((SHEETS / "pair_order.json").read_text())
    votes = defaultdict(list)
    boards = {}
    with open(SHEETS / "rating_pairs_all.csv", newline="") as f:
        for r in csv.DictReader(f):
            votes[r["pair_id"]].append(r["better_fit_a_or_b"].strip().lower())
            boards[r["pair_id"]] = r["board_id"]
    rows = []
    for pid, v in votes.items():
        w = pair_winner(v)
        row = {"pair": pid, "board": boards[pid], "votes": "".join("x" if x == "both" else x[0] for x in v), "winner": None}
        if w:
            win, lose = order[pid][w], order[pid]["b" if w == "a" else "a"]
            row["winner"] = win
            if model:
                for c in SCORE_COLUMNS:
                    m = model[boards[pid]]
                    if win in m and lose in m:
                        row[c] = m[win][c] > m[lose][c]
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--humans-only", action="store_true")
    ap.add_argument("--subset", choices=("all", "tune", "holdout"), default="all",
                    help="restrict to the tuning or holdout venues of eval/split.json")
    args = ap.parse_args()
    ratings = load_ratings()
    keep = split_venues(args.subset)
    if keep is not None:
        ratings = {b: {v: r for v, r in vr.items() if v in keep} for b, vr in ratings.items()}
    model = None if args.humans_only else load_model()

    for board, vr in ratings.items():
        venues = sorted(vr)
        truth = [np.mean(list(vr[v].values())) for v in venues]
        ag = rater_agreement(vr)
        print(f"\n== {board}  ({len(venues)} venues)")
        print("  rater agreement (Spearman):", {k: round(x, 2) for k, x in ag.items()},
              "mean", round(float(np.nanmean(list(ag.values()))), 2))
        if model:
            have = [i for i, v in enumerate(venues) if v in model[board]]
            for c in SCORE_COLUMNS:
                t = [truth[i] for i in have]
                p = [model[board][venues[i]][c] for i in have]
                print(f"  {c:16} n={len(have)} spearman={spearman(t, p):.2f} "
                      f"p@5={precision_at_k(t, p):.2f} ndcg={ndcg(t, p):.3f}")

    print("\n== hard negatives (humans' majority winner; model correct?)")
    for r in hard_negatives(ratings, model):
        print(" ", {k: v for k, v in r.items()})


if __name__ == "__main__":
    main()
