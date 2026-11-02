"""Pure scoring maths (numpy only): no network, no files."""
import numpy as np

from .config import IMAGE_WEIGHT, TEMPERATURE, TEXT_WEIGHT


def l2_normalize(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(v)
    if n == 0:
        raise ValueError("Cannot normalize a zero vector.")
    return v / n


def cosine(a, b) -> float:
    return float(np.dot(l2_normalize(a), l2_normalize(b)))


def mean_embedding(embeddings) -> np.ndarray:
    """Average of several embeddings, re-normalized (a venue's photos, or a board's images)."""
    return l2_normalize(np.mean([l2_normalize(e) for e in embeddings], axis=0))


def dimension_keys(anchors: dict) -> list[tuple[str, str]]:
    return [(s, d) for s, dims in anchors.items() for d in dims]


def score_dimension(embedding, anchors: dict, temperature: float = TEMPERATURE) -> float:
    """Contrastive 0-1 score: mean similarity to positives minus negatives, through a sigmoid.

    A heuristic, not a probability."""
    pos = np.mean([cosine(embedding, a) for a in anchors["positive"]])
    neg = np.mean([cosine(embedding, a) for a in anchors["negative"]])
    return float(1.0 / (1.0 + np.exp(-(pos - neg) / temperature)))


def vibe_profile(embedding, ontology_anchors: dict) -> np.ndarray:
    """One score per ontology dimension, in `dimension_keys` order."""
    return np.array([score_dimension(embedding, ontology_anchors[s][d])
                     for s, d in dimension_keys(ontology_anchors)])


def board_profile(image_embeddings, text_embedding, ontology_anchors: dict,
                  image_weight: float = IMAGE_WEIGHT, text_weight: float = TEXT_WEIGHT) -> np.ndarray:
    """A board's vibe profile: mean of its images' profiles blended with the text's profile."""
    img = np.mean([vibe_profile(e, ontology_anchors) for e in image_embeddings], axis=0)
    return image_weight * img + text_weight * vibe_profile(text_embedding, ontology_anchors)


def board_embedding(image_embeddings, text_embedding=None,
                    image_weight: float = IMAGE_WEIGHT, text_weight: float = TEXT_WEIGHT) -> np.ndarray:
    """The board as one vector: its images blended with its text. With no text (the person skipped the box)
    the images stand alone at full weight, not at 60% of a vector with nothing to blend."""
    if text_embedding is None:
        return mean_embedding(image_embeddings)
    return l2_normalize(image_weight * mean_embedding(image_embeddings)
                        + text_weight * l2_normalize(text_embedding))


def profile_match(board_prof, venue_prof) -> float:
    """Pearson correlation of two profiles across the dimensions.

    Raw profile scores crowd into a narrow band, so what matters is the shape (which dimensions
    stand out), not the level; correlation removes the level."""
    b, v = np.asarray(board_prof), np.asarray(venue_prof)
    if b.std() == 0 or v.std() == 0:
        return 0.0
    return float(np.corrcoef(b, v)[0, 1])


def reference_vector(venue_embeddings) -> np.ndarray:
    """The common 'a venue photo' component: the plain mean of a fixed set of venue vectors.

    Not normalized: it is only ever subtracted (see `centered_cosine`)."""
    return np.mean([l2_normalize(e) for e in venue_embeddings], axis=0)


def centered_cosine(board_emb, venue_emb, reference) -> float:
    """Cosine after subtracting the reference from both vectors.

    Venue photos share a large common component (it is a restaurant photo), which crowds raw cosines
    together. Subtracting a fixed reference leaves the part that differs between venues, so the score
    does not depend on which other venues were searched."""
    return cosine(np.asarray(board_emb) - reference, np.asarray(venue_emb) - reference)
