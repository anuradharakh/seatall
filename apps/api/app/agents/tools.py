# app/agents/tools.py
# The tools the ReAct orchestrator can call. Each is a THIN wrapper over an
# existing deterministic service — the agent decides *when* to call them (that's
# the agentic part); the tools themselves are predictable code (that's the
# reliable part). user_id / group_id are injected from the run config, never
# provided by the model.

from datetime import date as _date
from typing import Optional

from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig

from app.agents.context import current_ids, current_timezones
from app.services import clock
from app.registry import loader as registry
from app.services.user_db import (
    get_user_profile,
    find_mentioned_users,
    unknown_participant_names,
    store_guest_prefs,
    get_guest_records,
)
from app.services.group_resolver import (
    resolve_group_name,
    aggregate_group_preferences,
    build_group_info_with_guests,
    guest_prefs_to_profile,
)
from app.services.availability_service import get_availability
from app.services.places_service import PlacesService
from app.services.consensus import score_and_rank
from app.services.reservation_service import check_reservations
from app.services import availability_mock
from app.services import resolution
from app.persistence import plans as plan_store

_places = PlacesService()


# ── 1. Resolve who is coming ─────────────────────────────────────────────────
def _chat_guest(rec: dict) -> dict:
    """A person described only in chat (no SeatAll id) in the new profile shape."""
    return {
        "user_id": f"chat_guest:{rec['name'].strip().lower()}",
        "name": rec["name"],
        "member_type": "guest",
        "preferences": {
            "dietary": rec.get("dietary") or None,
            "cuisines_like": rec.get("cuisines") or None,
            "cuisines_dislike": rec.get("avoid") or None,
            "budget_tier": _dollars_to_tier(rec.get("budget_per_person")),
        },
        "meta": {"declined": [], "source": {"dietary": "stated_by_friend"}},
    }


def _dollars_to_tier(amount):
    if not amount:
        return None
    return 1 if amount <= 20 else 2 if amount <= 40 else 3 if amount <= 70 else 4


def _clarify(kind: str, question: str, options: list) -> dict:
    return {
        "resolved": False,
        "status": "needs_clarification",
        "clarify": {"about": kind, "question": question, "options": options},
        "note": "Ask the user this, then call resolve_participants again with the chosen "
                "group_id / member_ids. Never guess between the options.",
    }


@tool
def resolve_participants(
    people_text: str = "",
    person_names: Optional[list] = None,
    exclude_names: Optional[list] = None,
    group_id: Optional[str] = None,
    member_ids: Optional[list] = None,
    guest_preferences: Optional[list] = None,
    food_outing: bool = True,
    config: RunnableConfig = None,
) -> dict:
    """Resolve WHO is joining (by id) and combine everyone's preferences.

    Call this FIRST whenever the user mentions people, a friend, or a group
    ("dinner with my wine thursday group", "Sam and Minhae", "the team minus Anu").
      - people_text: the raw words that name the people/group.
      - person_names: every individual person name you heard (["Sam", "Kai"]).
      - exclude_names: people to leave out ("everyone except Minhae" -> ["Minhae"]).
      - group_id / member_ids: pass these ONLY after the user picked from a
        clarification you were given (never invent ids).
      - guest_preferences: preferences the user stated about someone NOT on SeatAll
        ("Jordan is vegan") as [{name, cuisines, dietary, avoid, budget_per_person}].
      - food_outing: False for coffee/drinks/non-food plans (no dietary questions).

    May return status "needs_clarification" (which group? which Sam?) — ask exactly
    that and call again. Otherwise returns members, pending invitees, combined
    preferences with fallbacks, conflicts, and data_gaps telling you who to ask
    about dietary ONCE, who must NEVER be asked, and what to confirm.
    """
    user_id, chat_id = current_ids(config)
    store_guest_prefs(chat_id, guest_preferences or [], user_id)
    visible = {p["user_id"] for p in resolution.visible_people(user_id)}

    # ── Group: explicit pick > this chat's group > mentioned in text ──
    group, group_note = None, None
    if group_id:
        group = next((g for g in resolution.groups_for(user_id, include_archived=True)
                      if g["group_id"] == group_id), None)
        if not group:
            return {"resolved": False, "status": "error",
                    "message": f"{group_id} is not one of this user's groups."}
    else:
        chat_group = resolution.group_for_chat(chat_id)
        r = resolution.resolve_group(user_id, people_text or "")
        if r["status"] == "matched":
            group = r["group"]
            if r.get("archived"):
                group_note = f"{group['name']} is an archived/past group — confirm they want the same people again."
        elif r["status"] in ("ambiguous", "unsure"):
            return _clarify("group", r["question"], r["options"])
        elif r["status"] == "not_found" and not chat_group:
            return _clarify("group", r["question"], r["your_groups"])
        if not group and chat_group and user_id in resolution.active_member_ids(chat_group):
            group = chat_group  # planning inside a group chat defaults to that group

    # ── People ──
    people = resolution.resolve_people(user_id, people_text or "", names=person_names)
    if people["ambiguous"] and not member_ids:
        first, opts = next(iter(people["ambiguous"].items()))
        labels = " or ".join(o["label"] for o in opts)
        return _clarify("person", f"Which {first.title()} do you mean: {labels}?", opts)

    chosen = [m for m in (member_ids or []) if m in visible or m == user_id]

    ids: list[str] = [user_id]
    pending: list[str] = []
    if group:
        ids += [m["user_id"] for m in group["members"] if m["status"] == "active"]
        pending = [m["user_id"] for m in group["members"] if m["status"] == "invited"]
    ids += people["matched"] + chosen

    if exclude_names:
        ex = resolution.resolve_people(user_id, " ".join(exclude_names))
        if ex["ambiguous"]:
            first, opts = next(iter(ex["ambiguous"].items()))
            return _clarify("person", f"Which {first.title()} should I leave out?", opts)
        ids = [i for i in ids if i not in set(ex["matched"])]

    ids = list(dict.fromkeys(ids))  # dedupe, keep order
    member_ids_out = [i for i in ids if i in resolution.USERS]
    guest_ids = [i for i in ids if i in resolution.GUESTS]

    # People described only in chat (no id) — fold in unless they're already known.
    known_names = {resolution._norm(resolution._person(i)["name"]) for i in ids}
    extra = [_chat_guest(r) for r in get_guest_records(chat_id, None)
             if resolution._norm(r["name"]) not in known_names]
    described = {resolution._norm(e["name"]) for e in extra}
    unknown = [n for n in people["unknown"] if resolution._norm(n) not in described]

    plan = resolution.build_plan_profile(
        user_id, member_ids_out, guest_ids, extra_guests=extra, group=group,
        food=food_outing, pending_ids=pending,
    )
    solo = plan["member_count"] == 1 and not unknown
    plan_store.record_participants(chat_id, user_id, group["group_id"] if group else None, member_ids_out)
    return {
        "resolved": not solo,
        "status": "solo" if solo else "resolved",
        "group_id": group["group_id"] if group else None,
        "group_name": group["name"] if group else None,
        "group_note": group_note,
        "member_ids": member_ids_out,          # SeatAll users -> pass to check_availability
        "guest_ids": guest_ids,
        "member_count": plan["member_count"],  # party size (pending members NOT included)
        "unknown_participants": unknown,       # not on SeatAll / not this user's contacts
        **plan,
    }


# ── 2. Check calendars ───────────────────────────────────────────────────────
@tool
def check_availability(member_ids: list, config: RunnableConfig = None) -> dict:
    """Check the group's calendars and return common free time windows.

    IMPORTANT: call this BEFORE asking the user what time they want. Only ask the
    user for a time if this returns members in `not_connected` (no calendar) and
    no usable `common_free_windows`. Pass the member_ids from resolve_participants
    (or just the current user for a solo plan).
    """
    user_id, _ = current_ids(config)
    _, venue_tz = current_timezones(config)
    ids = member_ids or [user_id]
    avail = get_availability(ids, venue_tz=venue_tz)
    return {
        "common_free_windows": [w["label"] for w in avail.get("common_free_windows", [])],
        "connected": avail.get("connected", []),
        "not_connected": avail.get("not_connected", []),
        "note": avail.get("note", ""),
    }


# ── 3. Search venues ─────────────────────────────────────────────────────────
@tool
def search_restaurants(
    name: Optional[str] = None,
    cuisine: Optional[str] = None,
    vibe: Optional[str] = None,
    dietary: Optional[list] = None,
    config: RunnableConfig = None,
) -> dict:
    """Search for candidate restaurants/venues in Chicago (returns up to 5).

    If the user asks for a SPECIFIC restaurant BY NAME (e.g. "Rose Mary",
    "book Alinea"), pass that in `name` — this looks the place up directly. Google
    Places matches partial/misspelled names, so pass the name as the user typed it.

    Otherwise keep it BROAD: only pass `cuisine` if the user actually named one —
    leaving it off lets ranking consider everyone's full range of cuisines. Always
    pass every dietary need in `dietary` (e.g. ["vegan"]) so the candidate pool
    fits. `vibe` is an optional atmosphere word (cozy, lively, upscale…).

    The city is always Chicago for this pilot — you never need to ask or pass it.
    """
    dietary = [d for d in (dietary or []) if d]
    if name:
        # Named-venue lookup: let the name drive the query so Places can match it.
        query = name
    else:
        parts = []
        if cuisine:
            parts.append(cuisine)
        if vibe:
            parts.append(vibe)
        parts.extend(f"{d} friendly" for d in dietary)
        parts.append("restaurants")
        query = " ".join(parts)

    results = _places.search_restaurants(query=query, city="Chicago", max_results=5)
    return {"query": query, "city": "Chicago", "count": len(results), "venues": results}


# ── 4. Rank venues by group fit ──────────────────────────────────────────────
@tool
def rank_venues(
    venues: list,
    cuisines: Optional[list] = None,
    dietary: Optional[list] = None,
    avoid: Optional[list] = None,
    budget_target: Optional[int] = None,
    budget_tier: Optional[int] = None,
    config: RunnableConfig = None,
) -> dict:
    """Rank candidate venues 0–100 by how well they fit the group's preferences.

    Pass the `venues` from search_restaurants and what the group wants: `cuisines`
    (everyone's, ranked is fine), `dietary` needs (UNION across the group), things
    to `avoid`, and a budget: `budget_tier` (1–4, from resolve_participants'
    budget.tier) or a `budget_target` in dollars per person. Returns venues ordered best-first
    with a `group_match_score`, human-readable `match_reasons` and an `option_id` for each.
    """
    wanted = {
        "cuisines": [str(c).lower() for c in (cuisines or [])],
        "dietary": [str(d).lower() for d in (dietary or [])],
        "avoid": [str(a).lower() for a in (avoid or [])],
        "budget_target": budget_target or {1: 15, 2: 35, 3: 60, 4: 100}.get(budget_tier),
    }
    ranked = score_and_rank(venues or [], wanted)
    user_id, chat_id = current_ids(config)
    ranked = plan_store.record_options(chat_id, user_id, ranked)  # adds `option_id` to each venue
    return {"count": len(ranked), "ranked_venues": ranked}


# ── 5. Check table availability (MOCK backend) ───────────────────────────────
@tool
def check_table_availability(
    venue: dict,
    date: Optional[str] = None,
    time_of_day: Optional[str] = None,
    party_size: Optional[int] = None,
    category: str = "dining",
    subcategory: str = "casual_dinner",
    config: RunnableConfig = None,
) -> dict:
    """Check whether a specific venue has a table for this date/time/party size.

    Call this AFTER the user has picked a specific venue and a time, BEFORE you
    book. It returns a `status`:
      - "available"       — the table is open; you may proceed to book_reservation.
      - "slot_full"       — that time is taken; use `alternatives` (a list of nearby
                            HH:MM times) to propose other times, or suggest another
                            venue, then re-check.
      - "party_over_max"  — the group is larger than the venue seats (`max_party`);
                            suggest splitting or a bigger venue.
      - "closed"          — the venue is closed that day; pick another day/venue.
      - "timeout"         — the booking system didn't respond; tell the user and
                            offer to retry.
    Don't claim a table is held — this only checks. NOTE: availability is simulated
    for this pilot, so treat the result as the source of truth for the conversation.
    """
    _, group_id = current_ids(config)
    return availability_mock.check_slot(
        venue, date, time_of_day, party_size, category, subcategory, group_id
    )


# ── 6. Book (GUARDED) ────────────────────────────────────────────────────────
@tool
def book_reservation(
    venue: dict,
    date: Optional[str] = None,
    time_of_day: Optional[str] = None,
    party_size: Optional[int] = None,
    category: str = "dining",
    subcategory: str = "casual_dinner",
    config: RunnableConfig = None,
) -> dict:
    """Book (or produce a confirmable reservation link for) the chosen venue.

    This tool is GUARDED: it will REFUSE unless the required facts for this outing
    type are present (date, party size, and a resolved group/who). If it refuses,
    it tells you exactly what's missing — gather that from the user, then retry.
    Only call this once the user has picked a specific venue and confirmed they
    want to book it. `venue` is the chosen ranked venue dict.
    """
    user_id, group_id = current_ids(config)
    _, venue_tz = current_timezones(config)

    # ── Deterministic gate: enforce the registry's required slots. ──
    present = {
        "date": bool(date),
        "party_size": bool(party_size),
        "who": bool(user_id),  # at minimum the requester; group already resolved upstream
    }
    required = registry.required_slots(category, subcategory)
    missing = [slot for slot in required if not present.get(slot, False)]
    if missing:
        return {
            "booked": False,
            "reason": "missing_required_slots",
            "missing": missing,
            "message": f"Can't book yet — still need: {', '.join(missing)}.",
        }

    # Date sanity: no booking in the past. "Past" is judged on the VENUE's clock —
    # a 7pm Chicago dinner is still bookable at 5pm Chicago even when the server
    # (or the user, planning from another zone) has already rolled over to tomorrow.
    try:
        if date and _date.fromisoformat(date) < clock.today_in(venue_tz):
            return {
                "booked": False,
                "reason": "date_in_past",
                "message": f"{date} is already past in {clock.abbrev(venue_tz)} — pick an upcoming date.",
            }
    except ValueError:
        return {
            "booked": False,
            "reason": "bad_date_format",
            "message": "Date must be YYYY-MM-DD.",
        }

    # ── Final availability confirm (MOCK): the table may have vanished since we
    # last checked. If it's not available now, REFUSE and hand back the reason +
    # alternatives so the agent can replan instead of falsely confirming. ──
    slot = availability_mock.check_slot(
        venue, date, time_of_day, party_size, category, subcategory, group_id
    )
    if slot["status"] != availability_mock.AVAILABLE:
        return {
            "booked": False,
            "reason": slot["status"],
            "alternatives": slot.get("alternatives", []),
            "max_party": slot.get("max_party"),
            "message": slot["message"],
        }

    # ── Passed every gate: produce the confirmable reservation. ──
    annotated = check_reservations(
        [venue],
        date=date,
        time_of_day=time_of_day,
        party_size=party_size,
        city=None,
    )
    res = annotated[0] if annotated else {}
    reservation = res.get("reservation", {})
    # The time is venue-local — say so, so a user booking from another zone can't
    # read "7:00 PM" as their own clock.
    tz_label = clock.abbrev(venue_tz)
    when = reservation.get("for_time") or time_of_day
    return {
        "booked": True,
        "venue_name": venue.get("name"),
        "date": date,
        "time": when,
        "timezone": tz_label,
        "party_size": party_size,
        "status": reservation.get("status"),
        "opentable_url": reservation.get("opentable_search_url"),
        "message": (
            f"Reservation prepared for {venue.get('name')} on {date}"
            f"{(f' at {when} {tz_label}') if when else ''} for {party_size}. "
            f"{reservation.get('note', '')}"
        ),
    }


ALL_TOOLS = [
    resolve_participants,
    check_availability,
    search_restaurants,
    rank_venues,
    check_table_availability,
    book_reservation,
]
