"""The fixed venue reference used for centering (see scoring.centered_cosine).

Only Place IDs are stored. The photos are fetched live, embedded in memory and discarded, and the
resulting vector lives in memory for the life of the process: never write it to disk."""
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
