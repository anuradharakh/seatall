"""Is this the same event as one we already have? (cross-source dedupe, after the exact dedupe key misses)

Two listings from different sources are the same event when they fall on the same Chicago day, are at the same place, and have
similar titles. The place decides how much title evidence is needed:
  same venue words (or the same spot, within 150 m) -> titles must overlap a little (Jaccard >= .3 or similar text >= .6)
  one venue name inside the other ("House of Blues" / "Foundation Room at House of Blues") -> a room of a bigger venue can host
  a different show the same night, so titles must agree strongly (>= .6 / .75)
  no venue on one side -> never matched (we do not guess)
Pure functions, no database: the store asks `same_event` about each same-day candidate.
"""

import difflib
import math

from app.events import _norm

_VENUE_FILLER = {"the", "at", "of", "and", "il", "illinois"}
_TITLE_STOP = {"the", "a", "an", "at", "of", "and", "vs", "v", "live", "tour", "tickets", "presents", "with", "in", "chicago", "il", "show"}
SAME_SPOT_KM = 0.15


def venue_words(venue: str | None) -> frozenset[str]:
    """The words that name a place: no filler and no "Chicago" ("House of Blues Chicago" = "House of Blues"),
    unless that is all there is ("The Chicago Theatre" stays {chicago, theatre})."""
    words = ["theatre" if w == "theater" else w for w in _norm(venue).split() if w not in _VENUE_FILLER]
    return frozenset(w for w in words if w != "chicago") or frozenset(words)


def title_words(title: str) -> frozenset[str]:
    return frozenset(w for w in _norm(title).split() if w not in _TITLE_STOP)


def _km(a_lat, a_lng, b_lat, b_lng) -> float:
    p = math.pi / 180
    h = math.sin((b_lat - a_lat) * p / 2) ** 2 + math.cos(a_lat * p) * math.cos(b_lat * p) * math.sin((b_lng - a_lng) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def _place(a, b) -> str | None:
    """'same' (same words or same spot), 'inside' (one name within the other) or None."""
    wa, wb = venue_words(a["venue_name"]), venue_words(b["venue_name"])
    if not wa or not wb:
        return None
    if wa == wb:
        return "same"
    if None not in (a["lat"], a["lng"], b["lat"], b["lng"]) and _km(a["lat"], a["lng"], b["lat"], b["lng"]) <= SAME_SPOT_KM:
        return "same"
    return "inside" if wa <= wb or wb <= wa else None


def title_similarity(a: str, b: str) -> tuple[float, float]:
    """(word overlap, text similarity) of two titles, ignoring filler words like 'live', 'tour', 'vs'."""
    wa, wb = title_words(a), title_words(b)
    jaccard = len(wa & wb) / len(wa | wb) if wa | wb else 0.0
    return jaccard, difflib.SequenceMatcher(None, " ".join(sorted(wa)), " ".join(sorted(wb))).ratio()


def same_event(a: dict, b: dict) -> bool:
    """a and b: dicts with title, venue_name, lat, lng. Both are already known to be on the same local day."""
    place = _place(a, b)
    if place is None:
        return False
    jaccard, ratio = title_similarity(a["title"], b["title"])
    return (jaccard >= 0.3 or ratio >= 0.6) if place == "same" else (jaccard >= 0.6 or ratio >= 0.75)
