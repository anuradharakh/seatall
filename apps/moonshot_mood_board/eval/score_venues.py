"""Score every eval venue (rounds 1 and 2) against every board (5 boards) with the model.

Venue photos are fetched live from Places, embedded in memory and discarded. Only
{board_id, venue_id, scores, model_id} are written, to eval/results/ (git-ignored).

Run from apps/moonshot_mood_board (needs `gcloud auth application-default login`):
    .venv/bin/python -m eval.score_venues                 # all venues
    .venv/bin/python -m eval.score_venues --venues v01,v05
    .venv/bin/python -m eval.score_venues --fetch-only    # photo counts only, no Gemini calls
"""
import argparse
import csv
import json

from src import config
from src.places import fetch_photos


def read_venues(only):
    """Round 1 and round 2 venues together."""
    rows = []
    for name in ("venues.csv", "venues_round2.csv"):
        with open(config.EVAL_DIR / name, newline="") as f:
            rows += list(csv.DictReader(f))
    return [r for r in rows if not only or r["venue_id"] in only]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--venues", help="comma-separated venue ids, e.g. v01,v05")
    ap.add_argument("--fetch-only", action="store_true", help="fetch photos and report counts; no embedding")
    args = ap.parse_args()
    venues = read_venues(set(args.venues.split(",")) if args.venues else None)

    if args.fetch_only:
        for v in venues:
            photos = fetch_photos(v["place_id"])
            print(v["venue_id"], f"{len(photos)} photos", [f"{len(p.data) // 1024} KB" for p in photos])
        return

    # Imported here so --fetch-only works without Gemini credentials.
    from src import embeddings as emb
    from src import scoring

    boards = [b for name in ("boards.json", "boards_round2.json")
              for b in json.loads((config.EVAL_DIR / name).read_text())]
    anchors = emb.ontology_anchors()
    board_data = {}
    for b in boards:
        imgs = [emb.mood_image_embedding(f) for f in b["images"]]
        txt = emb.embed_text(b["text"])
        board_data[b["board_id"]] = (scoring.board_profile(imgs, txt, anchors), scoring.board_embedding(imgs, txt))

    venue_embs = {}                                        # in memory only, never written
    for v in venues:
        photos = fetch_photos(v["place_id"])
        if not photos:
            print(v["venue_id"], "has no photos; skipped")
            continue
        venue_embs[v["venue_id"]] = scoring.mean_embedding([emb.embed_image_bytes(p.data, p.mime_type) for p in photos])
        del photos                                         # discard the images
        print(v["venue_id"], "embedded")

    out_dir = config.EVAL_DIR / "results"
    out_dir.mkdir(exist_ok=True)
    with open(out_dir / "model_scores.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["board_id", "venue_id", "profile_match", "direct_cosine", "centered_cosine", "n_photos", "model_id"])
        for vid, venue_emb in venue_embs.items():
            # Reference = the other venues in this run, so a venue never helps center itself.
            reference = scoring.reference_vector([e for k, e in venue_embs.items() if k != vid])
            venue_prof = scoring.vibe_profile(venue_emb, anchors)
            for board_id, (b_prof, b_emb) in board_data.items():
                w.writerow([board_id, vid,
                            round(scoring.profile_match(b_prof, venue_prof), 4),
                            round(scoring.cosine(b_emb, venue_emb), 4),
                            round(scoring.centered_cosine(b_emb, venue_emb, reference), 4),
                            config.PHOTOS_PER_VENUE, config.EMBEDDING_MODEL])
    print("wrote", out_dir / "model_scores.csv")

if __name__ == "__main__":
    main()
