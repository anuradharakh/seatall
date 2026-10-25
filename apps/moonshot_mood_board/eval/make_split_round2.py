"""Fix the round-2 tune/holdout split in eval/split.json (key "round2"), once, before any round-2 rating is seen.

6 of the 20 new venues are held out (seed 7, at most one per venue type); the other 14 are for tuning.
Round 1's split is left as it is. Refuses to overwrite an existing round-2 split.

Run from apps/moonshot_mood_board:  .venv/bin/python -m eval.make_split_round2
"""
import csv
import json
import random

from src import config


def main():
    path = config.EVAL_DIR / "split.json"
    split = json.loads(path.read_text())
    if "round2" in split:
        raise SystemExit("round2 split already fixed; not overwriting")
    with open(config.EVAL_DIR / "venues_round2.csv", newline="") as f:
        venues = list(csv.DictReader(f))
    rng = random.Random(7)
    order = sorted(venues, key=lambda v: v["venue_id"])
    rng.shuffle(order)
    holdout, seen = [], set()
    for v in order:
        if v["type"] not in seen and len(holdout) < 6:
            holdout.append(v["venue_id"])
            seen.add(v["type"])
    tune = [v["venue_id"] for v in venues if v["venue_id"] not in holdout]
    split["round2"] = {"seed": 7, "holdout": sorted(holdout), "tune": sorted(tune)}
    path.write_text(json.dumps(split, indent=1) + "\n")
    print(split["round2"])


if __name__ == "__main__":
    main()
