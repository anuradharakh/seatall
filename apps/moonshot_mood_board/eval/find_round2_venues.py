"""Pick round-2 eval venues from Places Text Search. Writes only Place IDs and types (no names, ratings or photos).

Run from apps/moonshot_mood_board:  .venv/bin/python -m eval.find_round2_venues
Candidates need rating >= 4.0, >= 200 reviews and >= 3 photos. Chosen with a fixed seed.
"""
import csv
import random

import requests

from src import config

QUERIES = [  # (search text, our type label, how many to pick)
    ("nightclub dance club in Chicago", "nightclub", 4),
    ("live music venue in Chicago", "live_music", 4),
    ("cocktail bar in Chicago", "cocktail_bar", 3),
    ("rooftop bar in Chicago", "rooftop", 2),
    ("fine dining restaurant in Chicago", "restaurant", 2),
    ("brunch cafe in Chicago", "cafe", 2),
    ("sports bar in Chicago", "pub_sports_bar", 1),
    ("beer garden patio bar in Chicago", "patio", 2),
    ("lounge bar nightlife in Chicago", "lounge", 1),
]
SEARCH = "https://places.googleapis.com/v1/places:searchText"
MASK = "places.id,places.rating,places.userRatingCount,places.photos"


def candidates(text):
    r = requests.post(SEARCH, json={"textQuery": text, "pageSize": 20},
                      headers={"X-Goog-Api-Key": config.GOOGLE_PLACES_API_KEY, "X-Goog-FieldMask": MASK}, timeout=30)
    r.raise_for_status()
    return [p["id"] for p in r.json().get("places", [])
            if p.get("rating", 0) >= 4.0 and p.get("userRatingCount", 0) >= 200 and len(p.get("photos", [])) >= 3]


def main():
    with open(config.EVAL_DIR / "venues.csv", newline="") as f:
        taken = {r["place_id"] for r in csv.DictReader(f)}
    rng = random.Random(11)
    rows, n = [], 20
    for text, label, k in QUERIES:
        pool = [p for p in candidates(text) if p not in taken]
        pick = rng.sample(pool, min(k, len(pool)))
        taken.update(pick)
        rows += [(label, p) for p in pick]
        print(f"{label}: {len(pick)} of {k} (pool {len(pool)})")
    with open(config.EVAL_DIR / "venues_round2.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["venue_id", "place_id", "type", "expected_vibe"])
        for i, (label, p) in enumerate(rows, start=n + 1):
            w.writerow([f"v{i}", p, label, ""])
    print("wrote", len(rows), "venues")


if __name__ == "__main__":
    main()
