"""The fixed venue reference used for centering (see scoring.centered_cosine).

Only Place IDs are stored. The photos are fetched live, embedded in memory and discarded, and the
resulting vector lives in memory for the life of the process: never write it to disk."""
import csv

from . import config
from . import embeddings as emb
from . import scoring
from .places import fetch_photos


def build_reference(place_ids, n_photos: int = config.PHOTOS_PER_VENUE):
    """Reference vector from the venues' photos (a venue's vector is the mean of its photos)."""
    vecs = []
    for pid in place_ids:
        photos = fetch_photos(pid, n=n_photos)
        if photos:
            vecs.append(scoring.mean_embedding([emb.embed_image_bytes(p.data, p.mime_type) for p in photos]))
        del photos
    return scoring.reference_vector(vecs)


def eval_reference_place_ids() -> list[str]:
    """The default reference: the 40 eval venues (rounds 1 and 2). Place IDs only, as stored in eval/."""
    ids = []
    for name in ("venues.csv", "venues_round2.csv"):
        with open(config.EVAL_DIR / name, newline="") as f:
            ids += [r["place_id"] for r in csv.DictReader(f)]
    return ids
