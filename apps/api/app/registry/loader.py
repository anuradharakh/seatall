# app/registry/loader.py
# Loads categories.yaml (the "Event Metadata.xlsx" as config) and exposes lookups
# the orchestrator + booking gate use: which subcategories exist, what slots are
# required before booking, and whether dietary applies (food-context gating).

import os
from functools import lru_cache
from typing import Optional

import yaml

_YAML_PATH = os.path.join(os.path.dirname(__file__), "categories.yaml")

# Fallback used when the agent hasn't pinned a specific subcategory yet — a plain
# "dinner" request should behave like the most common case.
DEFAULT_CATEGORY = "dining"
DEFAULT_SUBCATEGORY = "casual_dinner"


@lru_cache(maxsize=1)
def _registry() -> dict:
    with open(_YAML_PATH, "r") as fh:
        return yaml.safe_load(fh) or {}


def _categories() -> dict:
    return _registry().get("categories", {}) or {}


def list_categories(include_deferred: bool = False) -> list[dict]:
    """All categories as [{key, label, deferred}], for surfacing options."""
    out = []
    for key, cat in _categories().items():
        deferred = bool(cat.get("deferred"))
        if deferred and not include_deferred:
            continue
        out.append({"key": key, "label": cat.get("label", key), "deferred": deferred})
    return out


def list_subcategories(category: str) -> list[dict]:
    """Bookable subcategories of a category as [{key, label, booking_mode}]."""
    cat = _categories().get(category, {}) or {}
    subs = cat.get("subcategories", {}) or {}
    return [
        {"key": k, "label": v.get("label", k), "booking_mode": v.get("booking_mode")}
        for k, v in subs.items()
    ]


def get_subcategory(category: str, subcategory: str) -> Optional[dict]:
    """The full config block for one subcategory, or None if unknown/deferred."""
    cat = _categories().get(category, {}) or {}
    return (cat.get("subcategories", {}) or {}).get(subcategory)


def resolve(category: Optional[str], subcategory: Optional[str]) -> dict:
    """Return a usable subcategory config, falling back to the default casual dinner
    when the agent hasn't pinned one yet. Always returns a dict (never None) so
    callers can rely on required_slots/dietary_relevant being present."""
    cfg = get_subcategory(category or "", subcategory or "")
    if cfg:
        return {"category": category, "subcategory": subcategory, **cfg}
    cfg = get_subcategory(DEFAULT_CATEGORY, DEFAULT_SUBCATEGORY) or {}
    return {"category": DEFAULT_CATEGORY, "subcategory": DEFAULT_SUBCATEGORY, **cfg}


def required_slots(category: Optional[str], subcategory: Optional[str]) -> list[str]:
    """Slots that must be known before this outing can be booked."""
    return list(resolve(category, subcategory).get("required_slots", []) or [])


def is_dietary_relevant(category: Optional[str], subcategory: Optional[str]) -> bool:
    """Whether dietary needs should filter/score this outing (food context)."""
    return bool(resolve(category, subcategory).get("dietary_relevant", False))


def booking_mode(category: Optional[str], subcategory: Optional[str]) -> str:
    """How this outing gets booked (reservation / walkin / …)."""
    return resolve(category, subcategory).get("booking_mode", "reservation")
