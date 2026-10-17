"""Write the blank rating sheets raters fill in. Only Place IDs and Google Maps links are used.

Raters open each link, look at the venue's photos on Google Maps (nothing is stored by us),
and score how well the venue fits the board. Expected vibes and expected winners stay hidden.

Run from this folder:  python make_rating_sheets.py
"""
import csv
import json
import random
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "sheets"
MAPS = "https://www.google.com/maps/search/?api=1&query=venue&query_place_id={}"


def read(name):
    with open(HERE / name, newline="") as f:
        return list(csv.DictReader(f))


def main():
    venues = read("venues.csv")
    link = {v["venue_id"]: MAPS.format(v["place_id"]) for v in venues}
    boards = json.loads((HERE / "boards.json").read_text())
    OUT.mkdir(exist_ok=True)

    with open(OUT / "rating_scores.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["rater", "board_id", "venue_id", "maps_link", "score_1_to_5"])
        for b in boards:
            order = [v["venue_id"] for v in venues]
            random.Random(b["board_id"]).shuffle(order)  # fixed order per board, not grouped by type
            for vid in order:
                w.writerow(["", b["board_id"], vid, link[vid], ""])

    # Swap a/b by position so the expected winner is not always first; the map is kept for scoring.
    pair_order = {}
    with open(OUT / "rating_pairs.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["rater", "pair_id", "board_id", "link_a", "link_b", "better_fit_a_or_b"])
        for p in read("hard_negatives.csv"):
            a, b = p["venue_a"], p["venue_b"]
            if random.Random(p["pair_id"]).random() < 0.5:
                a, b = b, a
            pair_order[p["pair_id"]] = {"a": a, "b": b}
            w.writerow(["", p["pair_id"], p["board_id"], link[a], link[b], ""])
    (OUT / "pair_order.json").write_text(json.dumps(pair_order, indent=2) + "\n")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
