# app/services/availability_mock.py
# Deterministic MOCK reservation-availability backend.
#
# WHY A MOCK (and not a live check): real restaurant availability is proprietary
# per booking platform and gated behind commercial partner agreements; automated
# scraping of those platforms violates their terms. The capstone's value was never
# the live lookup — the agent can't tell this JSON from a real Resy response — it's
# what the agent DOES around it: replanning when a slot vanishes, arbitrating the
# group against the alternatives, and confirming.
#
# A mock is also the better *instrument*. A live site returns "available" on a quiet
# Tuesday and teaches nothing; a simulated backend is reproducible (ground truth
# doesn't move while you measure) and lets us INJECT failure modes on demand — the
# 7:00 vanishing mid-flow, a party over the venue's max, a timeout. Pattern
# reference: tau2-bench.
#
# This module is the single swap-point. An approved OpenTable/Resy partner API would
# replace `check_slot()` and nothing upstream (tools, prompt, UI) changes.

import hashlib
import os
from functools import lru_cache

import yaml

from app.registry import loader as registry
from app.services.reservation_service import _to_clock

# ── Statuses the mock can return ─────────────────────────────────────────────
AVAILABLE = "available"            # table open — go ahead and book
SLOT_FULL = "slot_full"            # requested time taken — see `alternatives`
PARTY_OVER_MAX = "party_over_max"  # party bigger than the venue seats — see `max_party`
CLOSED = "closed"                  # venue closed that day
TIMEOUT = "timeout"                # backend didn't answer — agent must fail gracefully

_SCENARIO_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "registry", "availability_scenarios.yaml"
)

# Per-slot check counter, so a scenario can make a slot VANISH after N checks
# (the "7:00 was there, now it's gone" moment). Keyed per conversation so two
# chats don't interfere. In-memory on purpose: it's demo/eval state, and resetting
# between eval runs is exactly what you want. Call reset_counters() to zero it.
_CHECK_COUNTS: dict[str, int] = {}


def reset_counters() -> None:
    """Zero the vanishing-slot counters — call between reproducible eval runs."""
    _CHECK_COUNTS.clear()


@lru_cache(maxsize=1)
def _scenarios() -> list[dict]:
    """Load the injectable failure fixtures (empty list if the file has none)."""
    try:
        with open(_SCENARIO_PATH, "r") as fh:
            data = yaml.safe_load(fh) or {}
    except FileNotFoundError:
        return []
    return list(data.get("scenarios") or [])


def _norm(s) -> str:
    return (str(s) if s is not None else "").strip().lower()


def _scenario_for(name: str, date, clock) -> dict | None:
    """First fixture whose venue substring (and optional date/time) matches."""
    n = _norm(name)
    for sc in _scenarios():
        if _norm(sc.get("venue")) not in n:
            continue
        if sc.get("date") and str(sc["date"]) != str(date):
            continue
        if sc.get("time") and str(sc["time"]) != str(clock):
            continue
        return sc
    return None


def _alt_slots(clock: str | None, count: int = 3) -> list[str]:
    """Nearby times (HH:MM) around the requested one, within a plausible service
    window. Deterministic — same input, same suggestions."""
    if not clock or ":" not in clock:
        return []
    h, m = (int(x) for x in clock.split(":")[:2])
    base = h * 60 + m
    out: list[str] = []
    for off in (-30, 30, 60, -60, 90, -90, 120, 15, -15):   # nearest first, then widen
        t = base + off
        if 10 * 60 <= t <= 22 * 60 + 30:      # 10:00–22:30
            out.append(f"{t // 60:02d}:{t % 60:02d}")
        if len(out) >= count:
            break
    return out


def _bucket(*parts) -> int:
    """Stable 0–99 hash of the inputs — the deterministic 'organic' outcome."""
    raw = "|".join(_norm(p) for p in parts)
    return int(hashlib.sha256(raw.encode()).hexdigest()[:8], 16) % 100


def _pure_status(name, date, clock, party_size, gmax) -> str:
    """Status for a slot WITHOUT side effects — used to probe candidate alternative
    times. Deliberately ignores vanishing-slot fixtures (those describe the requested
    slot disappearing mid-flow, not the alternatives) and never touches the check
    counter, so probing 'is 7:30 open?' doesn't perturb anything."""
    if party_size and gmax and party_size > gmax:
        return PARTY_OVER_MAX
    sc = _scenario_for(name, date, clock)
    if sc and sc.get("vanish_after_checks") is None:
        forced = sc.get("status")
        if forced in (AVAILABLE, SLOT_FULL, TIMEOUT, CLOSED, PARTY_OVER_MAX):
            return forced
    return AVAILABLE if _bucket(name, date, clock, party_size) < 80 else SLOT_FULL


def _verified_alternatives(name, date, clock, party_size, gmax, count=3) -> list[str]:
    """Nearby times that the SAME backend actually reports available — so we never
    offer a time we haven't confirmed. Never includes the requested time itself."""
    out = []
    for t in _alt_slots(clock, count=6):          # widen the candidate net, then filter
        if t == clock:
            continue
        if _pure_status(name, date, t, party_size, gmax) == AVAILABLE:
            out.append(t)
        if len(out) >= count:
            break
    return out


def _result(status, name, date, clock, party_size, *, alternatives=None, max_party=None) -> dict:
    messages = {
        AVAILABLE: f"A table for {party_size or '?'} is available at {name}"
                   + (f" at {clock}." if clock else "."),
        SLOT_FULL: f"{name} is fully booked{f' at {clock}' if clock else ''} for {party_size or '?'}."
                   + (f" Nearby times: {', '.join(alternatives)}." if alternatives else ""),
        PARTY_OVER_MAX: f"{name} seats at most {max_party} for this outing type — a party of "
                        f"{party_size} is over the limit.",
        CLOSED: f"{name} is closed on {date or 'that day'}.",
        TIMEOUT: f"Couldn't reach the booking system for {name} in time — please try again.",
    }
    return {
        "status": status,
        "venue_name": name,
        "date": date,
        "time": clock,
        "party_size": party_size,
        "alternatives": alternatives or [],
        "max_party": max_party,
        "message": messages[status],
        # Honesty: this is a simulated backend, not a confirmed live table.
        "source": "mock",
        "live_checked": False,
    }


def check_slot(
    venue,
    date=None,
    time_of_day=None,
    party_size=None,
    category: str | None = None,
    subcategory: str | None = None,
    group_id: str = "default",
) -> dict:
    """Return an availability result for one venue/date/time/party.

    Order of decision (first match wins):
      1. Structural rule — party over the venue's registry max → PARTY_OVER_MAX.
      2. Scenario fixture — an injected outcome (incl. the vanishing slot).
      3. Deterministic fallback — a stable hash: mostly AVAILABLE, some SLOT_FULL,
         so ordinary flows work without any fixtures configured.
    """
    name = venue.get("name") if isinstance(venue, dict) else str(venue)
    clock = _to_clock(time_of_day)

    # 1. Structural: does the party even fit? (real constraint, from the registry)
    cfg = registry.resolve(category, subcategory)
    gmax = (cfg.get("group_size") or {}).get("max")
    if party_size and gmax and party_size > gmax:
        return _result(PARTY_OVER_MAX, name, date, clock, party_size, max_party=gmax)

    # 2. Injected scenario (the "inject a failure" dial).
    sc = _scenario_for(name, date, clock)
    if sc:
        forced = sc.get("status")
        vanish = sc.get("vanish_after_checks")
        if vanish is not None:
            key = f"{group_id}|{_norm(name)}|{date}|{clock}"
            seen = _CHECK_COUNTS.get(key, 0)
            _CHECK_COUNTS[key] = seen + 1
            forced = AVAILABLE if seen < vanish else SLOT_FULL
        if forced == SLOT_FULL:
            # A fixture may assert its own alternatives (author's ground truth);
            # otherwise offer only times this backend actually confirms open.
            alts = sc.get("alternatives") or _verified_alternatives(
                name, date, clock, party_size, gmax
            )
            return _result(SLOT_FULL, name, date, clock, party_size, alternatives=alts)
        if forced in (TIMEOUT, CLOSED, AVAILABLE):
            return _result(forced, name, date, clock, party_size)
        if forced == PARTY_OVER_MAX:
            return _result(PARTY_OVER_MAX, name, date, clock, party_size, max_party=gmax)

    # 3. Deterministic fallback — mostly available, ~20% full.
    if _bucket(name, date, clock, party_size) < 80:
        return _result(AVAILABLE, name, date, clock, party_size)
    alts = _verified_alternatives(name, date, clock, party_size, gmax)
    return _result(SLOT_FULL, name, date, clock, party_size, alternatives=alts)
