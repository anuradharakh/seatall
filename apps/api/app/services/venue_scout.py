"""Venue Scout (S24d): find places that actually have a table, before the group sees them.

Today options are shown before any table check, so a group can vote for a place with no table. The scout runs a
fixed sequence, with no LLM inside: search Google Places, rank by the group's combined preferences, check the top
SEATALL_SCOUT_CANDIDATES (default 5) at the booking service for the plan's date and party size, drop the ones that
can't seat the group that day, and return the best SHOW (3). The agent decides when to call it and how to present
the results; the scout never holds, books or votes.

Fails soft, never inventing: the booking service down -> the ranked places marked "unknown"; nothing that can seat
the group -> "none_available" with the reasons; no date or party size yet -> the ranked places, not checked.

Each venue's availability (`check`):
  open          a table near the requested time, or open slots that day when no time was given
  other_times   open that day, but not near the requested time
  no_tables     no open table that day (full or closed: the provider doesn't say which)
  too_small     the venue can't seat a party this size
  unknown       the booking service didn't answer for it
  not_a_restaurant  Google doesn't type it as a place to eat or drink (a bowling alley, a museum): no table is checked,
                the agent never reports one, and they book on the venue's site. Kept after the places with tables.
"""

import logging
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from app.services import booking_provider as provider
from app.services.consensus import score_and_rank

log = logging.getLogger(__name__)

SHOW = 3
KEEP = ("open", "other_times", "not_a_restaurant")

# Google's primary types for places that take a dining-table booking. The demo booking service accepts ANY place and
# returns its dinner seatings, so a bowling alley "had openings at 5:00, 6:30, 8:00 PM" (scenario traces): only these
# are checked. A place with no type is checked as before.
FOOD_AND_DRINK = {"restaurant", "bar", "pub", "wine_bar", "cocktail_bar", "sports_bar", "lounge_bar", "bar_and_grill",
                  "brewpub", "cafe", "coffee_shop", "bakery", "bistro", "diner", "steak_house", "food_court",
                  "dessert_shop", "brunch_restaurant"}


def takes_tables(place: dict) -> bool:
    t = (place.get("type") or "").strip().lower()
    return not t or t in FOOD_AND_DRINK or t.endswith("_restaurant")


def candidates() -> int:
    return max(1, int(os.getenv("SEATALL_SCOUT_CANDIDATES", "5")))


@dataclass(frozen=True)
class Check:
    status: str                              # open | other_times | no_tables | too_small | unknown
    times: tuple[str, ...] = ()              # open local HH:MM times that day
    max_party: int | None = None
    cancellation_policy: dict | None = None


@dataclass
class Result:
    status: str                              # ok | only_other_times | none_available | availability_unknown
                                             # | not_checked | no_results | no_tables_to_check (none is a restaurant)
    venues: list[dict] = field(default_factory=list)
    dropped: dict = field(default_factory=dict)     # reason -> count
    checked: int = 0


# ── Pure: from one venue's open slots to a check, and from checks to what the group sees ───────────────────────

def classify(times: list[str] | None, want: str | None, max_party: int | None = None, policy: dict | None = None,
             near=None) -> Check:
    """`times` None = the venue can't seat the party; [] = no open table that day. `near(times, want)` says whether
    one of the times is close to the requested one (booking_flow's rule)."""
    if times is None:
        return Check("too_small", (), max_party, policy)
    if not times:
        return Check("no_tables", (), max_party, policy)
    if want and near is not None and not near(times, want):
        return Check("other_times", tuple(times), max_party, policy)
    return Check("open", tuple(times), max_party, policy)


def summary(check: Check, want: str | None) -> str:
    """A short note for the agent (never on the vote cards): "tables open 17:00, 18:30, 20:00". The times are listed
    (a range only when there are many), so the agent can offer the ones that exist: 19:00 is not "17:00–21:30"
    when seatings are every 90 minutes. Up to 13 are listed: the demo's brunch, lunch and dinner seatings."""
    span = ", ".join(check.times) if len(check.times) <= 13 else f"{check.times[0]}–{check.times[-1]}"
    if check.status == "open":
        return f"a dining table near {want}" + (f" (open {span})" if span else "") if want else f"dining tables open {span}"
    if check.status == "other_times":
        return f"no dining table near {want}; tables open {span}"
    if check.status == "not_a_restaurant":
        return "not a restaurant: no table to check (they book on the venue's site)"
    if check.status == "unknown":
        return "availability unknown (the booking system didn't answer)"
    return {"no_tables": "no open tables that day", "too_small": "can't seat the group"}.get(check.status, check.status)


def select(ranked: list[dict], checks: list[Check], want: str | None, show: int = SHOW) -> tuple[list[dict], Counter]:
    """The best `show` that can seat the group, in rank order: tables near the time first, then other times that
    day. Returns them (with `availability` and `availability_status`) and why the others were dropped."""
    dropped = Counter(c.status for c in checks if c.status not in KEEP)
    pairs = list(zip(ranked, checks))
    ordered = [p for status in KEEP for p in pairs if p[1].status == status]
    chosen = []
    for venue, check in ordered[:show]:
        chosen.append({**venue, "availability_status": check.status, "availability": summary(check, want),
                       # for the options card's table line (readiness plan A6): what was asked, what's open
                       "table_check": {"status": check.status, "near": want, "times": list(check.times[:4])},
                       **({"max_party": check.max_party} if check.max_party else {}),
                       **({"cancellation_policy": check.cancellation_policy} if check.cancellation_policy else {})})
    return chosen, dropped


# ── The sequence ──────────────────────────────────────────────────────────────────────────────────────────────

def _check_venue(place: dict, date: str, party_size: int, want: str | None) -> Check:
    from app.services import booking_flow
    try:
        venue, slots = booking_flow._open_slots(place, date, party_size)
    except provider.ProviderError:
        return Check("unknown")
    times = None if slots is None else [t for t, _ in slots]

    def near(ts, w):
        return booking_flow._find_slot([(t, t) for t in ts], w) is not None    # within booking's match window
    return classify(times, want, venue.get("max_party_size"), venue.get("cancellation_policy"), near)


def scout(places: list[dict], wanted: dict, date: str | None, party_size: int | None, want: str | None) -> Result:
    """Rank `places` (from the Places search) for the group and keep the ones with a table. Never raises for the
    booking service: down is reported as "availability_unknown"."""
    if not places:
        return Result("no_results")
    ranked = score_and_rank(places, wanted)
    if not date or not party_size:
        return Result("not_checked", [{**v, "availability_status": "not_checked",
                                       "availability": "not checked yet (no date or party size)"} for v in ranked[:SHOW]])
    top = ranked[:candidates()]
    not_checked = Check("not_a_restaurant")
    try:
        with ThreadPoolExecutor(max_workers=len(top)) as pool:
            checks = list(pool.map(lambda v: _check_venue(v, date, party_size, want) if takes_tables(v) else not_checked,
                                   top))
    except provider.ProviderUnavailable:
        log.warning("scout: the booking service is down; showing ranked venues, availability unknown")
        unknown = Check("unknown")
        return Result("availability_unknown", [{**v, "availability_status": "unknown",
                                                "availability": summary(unknown, want)} for v in top[:SHOW]],
                      checked=0)
    chosen, dropped = select(top, checks, want)
    if not chosen:
        return Result("none_available", [], dict(dropped), len(top))
    if all(v["availability_status"] == "not_a_restaurant" for v in chosen):
        return Result("no_tables_to_check", chosen, dict(dropped), 0)       # nothing here takes a table booking
    checked = sum(c.status != "not_a_restaurant" for c in checks)
    if want and not any(v["availability_status"] == "open" for v in chosen):
        return Result("only_other_times", chosen, dict(dropped), checked)  # "ok" read as "a table at 7" (audit)
    return Result("ok", chosen, dict(dropped), checked)
