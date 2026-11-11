# app/agents/tools.py
# The tools the ReAct orchestrator can call. Each is a THIN wrapper over an
# existing deterministic service — the agent decides *when* to call them (that's
# the agentic part); the tools themselves are predictable code (that's the
# reliable part). user_id / group_id are injected from the run config, never
# provided by the model.

import logging
from datetime import datetime
from zoneinfo import ZoneInfo
import re
from typing import Optional

from langchain_core.tools import tool
from sqlalchemy import select
from langchain_core.runnables import RunnableConfig

from app.agents import plan_status
from app.agents.context import bind_plan, current_ids, current_plan_ref, current_timezones, run_state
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

log = logging.getLogger(__name__)
from app.services import booking_flow, resolution
from app.db.models import User
from app.db.session import session_scope
from app.memory import notes as notes_memory
from app.memory import preferences as prefs_memory
from app.memory.preferences import plan_overrides
from app.persistence import plans as plan_store
from app.persistence import rsvp as rsvp_store
from app.persistence import availability as availability_store
from app.persistence import confirmations
from app.persistence import plan_edits, plan_suggestions, votes
from app.persistence.plan_chat import PlanActionError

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
        "note": "Nobody was resolved: only the person can pick between these (never a guess). With their answer, "
                "resolve_participants again with the chosen group_id / member_ids.",
    }


@tool
def resolve_participants(
    people_text: str = "",
    person_names: Optional[list] = None,
    exclude_names: Optional[list] = None,
    group_id: Optional[str] = None,
    member_ids: Optional[list] = None,
    guest_preferences: Optional[list] = None,
    food_outing: Optional[bool] = None,
    at_home: Optional[bool] = None,
    replace_people: bool = False,
    options_after_invite: Optional[str] = None,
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
      - food_outing: True for a meal, False for a plan with no food; leave it out when unsure. Dietary needs
        are shown (and asked about) only for a food outing; restaurant searches always include them anyway.
      - at_home: True for a plan at someone's home (a potluck, a game night, a dinner party): there is no venue
        and no shared bill, so no budget comes back.
      - replace_people: True ONLY when the person says these are the only people ("just me and Beste").
        Otherwise names are ADDED to whoever is already in the plan; nobody is dropped by omission.
      - options_after_invite: when someone joins a plan that already has places, pass "keep" (share the
        organizer's picks as they are) or "refresh" (re-rank them for everyone now in the plan) if the person said
        which. Leave it out if they didn't say: the picks are kept.
    In a private chat, people are added to an existing plan only when the person names them in their own message
    (status "not_named" otherwise: nobody was added).

    May return status "needs_clarification" (which group? which Sam?) — ask exactly
    that and call again. Otherwise returns members, pending invitees, combined
    preferences with fallbacks, conflicts, and data_gaps telling you who to ask
    about dietary ONCE, who must NEVER be asked, and the speaker's own guessed preferences to confirm.
    """
    user_id, chat_id = current_ids(config)
    bind = lambda pid: bind_plan(config, pid)                      # a tool that creates a plan tells the run
    store_guest_prefs(chat_id, guest_preferences or [], user_id, current_plan_ref(config), bind)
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

    # Adding is additive: whoever is already in this plan stays unless named in exclude_names (or replace_people).
    with session_scope() as s:
        already = plan_store.participant_user_ids(s, chat_id, current_plan_ref(config))
    if not replace_people:
        ids += [i for i in already if i not in ids]

    if exclude_names:
        ex = resolution.resolve_people(user_id, " ".join(exclude_names))
        if ex["ambiguous"]:
            first, opts = next(iter(ex["ambiguous"].items()))
            return _clarify("person", f"Which {first.title()} should I leave out?", opts)
        ids = [i for i in ids if i not in set(ex["matched"])]

    ids = list(dict.fromkeys(ids))  # dedupe, keep order
    with session_scope() as s:
        left_out = rsvp_store.declined_user_ids(s, chat_id, current_plan_ref(config)) - {user_id}   # said "can't make it": their prefs don't count
    ids = [i for i in ids if i not in left_out]
    member_ids_out = [i for i in ids if i in resolution.USERS]
    guest_ids = [i for i in ids if i in resolution.GUESTS]

    # In a private chat, adding someone to a plan that already exists invites them into the plan and its chat. The
    # person naming them in their own message is the yes (it used to be a question plus a model-set confirm_invite
    # flag); when they didn't name them, SeatAll would be guessing, so nobody is added until they do.
    newcomers = [i for i in member_ids_out if i not in already and i != user_id]
    shared = ((config or {}).get("configurable") or {}).get("shared") or resolution.group_for_chat(chat_id) is not None
    if already and newcomers and not shared:
        # named by the person, in this message or the one just before ("I'm going with Anu" / "add her too"), or a
        # member of a group they named ("add my Thursday group"): only someone nothing they said points to is held back
        said = resolution._norm(f"{run_state(config).get('user_message') or ''} {_previous_words(config) or ''}")
        group_named = bool(group) and any(resolution._norm(w) and resolution._norm(w) in said
                                          for w in [group.get("name") or ""] + list(group.get("aliases") or []))
        group_members = {m["user_id"] for m in group["members"]} if group else set()
        unnamed = [i for i in newcomers
                   if resolution._norm(resolution._person(i)["name"]).split(" ")[0] not in said.split()
                   and not (group_named and i in group_members)]
        if unnamed:
            names = " and ".join(resolution._person(i)["name"] for i in unnamed)
            return {"resolved": False, "status": "not_named",
                    "not_added": names, "note": f"Nobody was added: {names} wasn't named in this message. Someone "
                                                "joins this plan when the person names them."}

    # People described only in chat (no id) — fold in unless they're already known.
    known_names = {resolution._norm(resolution._person(i)["name"]) for i in ids}
    extra = [_chat_guest(r) for r in get_guest_records(chat_id, None, current_plan_ref(config))
             if resolution._norm(r["name"]) not in known_names]
    described = {resolution._norm(e["name"]) for e in extra}
    unknown = [n for n in people["unknown"] if resolution._norm(n) not in described]

    with session_scope() as s:
        overrides = plan_overrides(s, chat_id, current_plan_ref(config))       # this plan's one-off / friend-stated preferences
        budget_set = plan_store.plan_budget(s, chat_id, current_plan_ref(config))   # said in chat: survives a new roster
    food = _is_food(config, food_outing)
    plan = resolution.build_plan_profile(
        user_id, member_ids_out, guest_ids, extra_guests=extra, group=group,
        food=food, pending_ids=pending, overrides=overrides, plan_budget=budget_set,
    )
    if _is_home(config, at_home):
        # At someone's home everyone brings what they agreed on: no bill, so nothing to say about a budget (the
        # potluck replies passed on "budgets range from $ to $$$"). The plan block leaves it out too.
        run_state(config)["at_home"] = True
        plan.pop("budget", None)
        plan["conflicts"] = [c for c in plan.get("conflicts") or [] if c.get("type") != "budget"]
    if not food:
        # Only once we know it's food (the outing sheet's "food: yes", or the model said so): a birthday at home or a
        # zoo trip never talks about gluten-free and vegan. Searches still use everyone's needs (_plan_dietary).
        plan.pop("dietary_must_accommodate", None)
    solo = plan["member_count"] == 1 and not unknown
    recorded = plan_store.record_participants(chat_id, user_id, group["group_id"] if group else None, member_ids_out,
                                              current_plan_ref(config), bind)
    invited = recorded.get("invited") or []
    reranked = _rerank_saved_options(config, chat_id, user_id, plan) if invited and options_after_invite == "refresh" else None
    return {
        "invited": invited,                    # just added and told (bell alert + a line in the plan chat)
        **({"options_reranked_for_everyone": reranked} if reranked else {}),
        # SeatAll itself adds the invite line to the reply (runner.invite_line): no instruction to announce it here,
        # which the model obeyed by ending its turn before the plan's next step.
        **({"plan_chat": "SeatAll tells the person about the invite and the shared plan chat itself: don't repeat "
                         "it, carry on with the plan.",
            "plan_chat_id": recorded["plan_chat_id"]} if invited and recorded.get("plan_chat_id") else {}),
        "resolved": True,                      # a solo plan is resolved too: `status` says "solo"
        "status": "solo" if solo else "resolved",
        "group_id": group["group_id"] if group else None,
        "group_name": group["name"] if group else None,
        "group_note": group_note,
        "member_ids": member_ids_out,          # SeatAll users -> pass to check_availability
        "guest_ids": guest_ids,
        "member_count": plan["member_count"],  # party size (pending members NOT included)
        "unknown_participants": unknown,       # not on SeatAll / not this user's contacts
        **_without_who_declined(plan),
        "privacy": "dietary_must_accommodate and the other needs are the group's, combined: talk about them in "
                   "aggregate and never say which person has which, unless they said it themselves in this chat.",
        **_remembered(chat_id, user_id, current_plan_ref(config)),
    }


def _remembered(chat_id: str, user_id: str, plan_ref: str | None) -> dict:
    """What SeatAll remembers about the group and the speaker (soft hints), with who's coming (batch 4e): a second
    tool call the model had to remember to make. Nothing when there is nothing to say."""
    found = notes_memory.recall_for_plan(chat_id, user_id, "", plan_ref)
    hints = {k: v for k, v in found.items() if k in ("memories", "people_lean") and v}
    return {"remembered": {**hints, "note": "Soft hints: what people say now wins."}} if hints else {}


# What a declined field is called when the agent is told not to ask about it
_TOPICS = {"budget_tier": "budget", "dietary": "dietary needs", "cuisines_like": "favourite cuisines",
           "cuisines_dislike": "cuisines they avoid", "vibes": "vibe", "home_area": "where they live",
           "max_travel_minutes": "travel time", "transport": "how they get around", "preferred_times": "usual times"}


def _without_who_declined(plan: dict) -> dict:
    """The profile for the model with WHO declined what removed, no one person's usual times, and no default area
    passed off as the group's: it read out "Anu has a specific budget, so we won't
    ask them about that" (scenario traces). It only needs the topics no one in this plan is asked about; the code
    already uses the fallback for them. The names stay inside build_plan_profile."""
    gaps = dict(plan.get("data_gaps") or {})
    declined = gaps.pop("do_not_ask", None) or []
    topics = sorted({_TOPICS.get(f, f.replace("_", " ")) for d in declined for f in d.get("fields") or []})
    if topics:
        gaps["do_not_ask_about"] = topics
    out = {**plan, "data_gaps": gaps}
    scheduling = dict(plan.get("scheduling") or {})
    if scheduling.get("use_preferred_times"):
        # names only: the agent repeated "Minhae usually prefers weekday evenings" (check_availability already uses the
        # usual times, at group level, so the model never needs one person's)
        scheduling["use_preferred_times"] = [p.get("name") for p in scheduling["use_preferred_times"]]
        out["scheduling"] = scheduling
    location = plan.get("location") or {}
    if location.get("source") in ("organizer", "default"):
        # Never search silently near the organizer's own home, or "the Loop" by default (decided 2026-10-24): with no
        # area chosen and no usual one for the group, search across Chicago and offer to narrow it down.
        out["location"] = {"area": None, "source": "not chosen",
                           "note": "No area chosen and no usual one for this group: search across Chicago, and offer "
                                   "to narrow it down by area."}
    return out


def _is_home(config, said: Optional[bool]) -> bool:
    """A plan at someone's home: what the model said, else live routing (its restaurant level is "none" at home)."""
    if said is not None:
        return bool(said)
    return (run_state(config).get("routing") or {}).get("restaurants") == "none"


def _is_food(config, said: Optional[bool]) -> bool:
    """Does this outing involve eating? What the model said wins; else live routing's activity (the outing sheet's
    `food` column: only "yes" counts; "maybe", "no" and not known are not food)."""
    if said is not None:
        return bool(said)
    return ((run_state(config).get("routing") or {}).get("food") == "yes")


def _plan_dietary(config, chat_id: str, said: Optional[list]) -> list[str]:
    """The dietary needs a search ranks by: what the model passed, plus everyone in the plan's (in code, so a need
    is never dropped because the model didn't copy it over, or because it wasn't shown for a non-food outing)."""
    out = [str(d).lower() for d in (said or []) if d]
    try:
        with session_scope() as s:
            plan = plan_store.current_plan(s, chat_id, current_plan_ref(config))
            if plan is None:
                return out
            members = plan_store.participant_user_ids(s, chat_id, str(plan.id))
            overrides = plan_overrides(s, chat_id, str(plan.id))
        if not members:
            return out
        extra = [_chat_guest(r) for r in get_guest_records(chat_id, None, current_plan_ref(config))]
        profile = resolution.build_plan_profile(members[0], members, [], extra_guests=extra, food=True,
                                                overrides=overrides)
        out += [str(d).lower() for d in profile.get("dietary_must_accommodate") or []]
    except Exception:
        log.warning("could not read the plan's dietary needs (chat=%s)", chat_id, exc_info=True)
    return list(dict.fromkeys(out))


def _saved_option_names(chat_id: str, plan_ref: Optional[str], limit: int = 5) -> list[str]:
    """The names of the plan's top saved options (what the organizer has seen so far)."""
    from app.db.models import PlanOption
    with session_scope() as s:
        plan = plan_store.current_plan(s, chat_id, plan_ref)
        if plan is None:
            return []
        return list(s.scalars(select(PlanOption.name).where(PlanOption.plan_id == plan.id)
                              .order_by(PlanOption.rank).limit(limit)))


def _saved_venues(config, chat_id: str) -> list[dict]:
    """The plan's saved options as venues (their snapshot), for ranking again."""
    from app.db.models import PlanOption
    with session_scope() as s:
        plan = plan_store.current_plan(s, chat_id, current_plan_ref(config))
        if plan is None:
            return []
        return [{**(o.snapshot or {}), "place_id": o.external_id, "name": o.name}
                for o in s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id).order_by(PlanOption.rank))]


def _rerank_saved_options(config, chat_id: str, user_id: str, profile: dict) -> list[str]:
    """Re-score the plan's saved options with everyone's combined preferences (after someone joined and the
    organizer chose "suit us all"). Recommended places stay on top. Returns the new order (names)."""
    from app.db.models import PlanOption
    with session_scope() as s:
        plan = plan_store.current_plan(s, chat_id, current_plan_ref(config))
        if plan is None:
            return []
        venues = [{**(o.snapshot or {}), "place_id": o.external_id, "name": o.name}
                  for o in s.scalars(select(PlanOption).where(PlanOption.plan_id == plan.id))]
    if not venues:
        return []
    budget = (profile.get("budget") or {}).get("tier")
    wanted = {"cuisines": [str(c).lower() for c in profile.get("cuisines_ranked") or []],
              "dietary": [str(d).lower() for d in profile.get("dietary_must_accommodate") or []],
              "avoid": [str(a).lower() for a in profile.get("cuisines_avoid") or []],
              "budget_target": {1: 15, 2: 35, 3: 60, 4: 100}.get(budget)}
    ranked = plan_store.record_options(chat_id, user_id, score_and_rank(venues, wanted), current_plan_ref(config),
                                       lambda pid: bind_plan(config, pid))
    return _saved_option_names(chat_id, current_plan_ref(config), limit=len(ranked)) or [v["name"] for v in ranked]


# ── 2. Check calendars ───────────────────────────────────────────────────────
@tool
def check_availability(member_ids: list, date: Optional[str] = None, config: RunnableConfig = None) -> dict:
    """Find when the group can meet, using the best source for each person: their calendar,
    then free times they entered for this plan, then the preferred times on their profile.

    IMPORTANT: call this BEFORE asking the user what time they want. The common times come as
    `common_free_windows` (from calendars or entered times: people are free then), `within_usual_times` (no calendar:
    the times fit people's usual times, which is not the same as free) or `common_windows` (a mix; `based_on` says
    which); propose one. If `proposed_times` is returned (someone's availability is unknown,
    or nothing overlaps), offer those 2-3 times and let the group pick; people in
    `no_availability_info` can say when they're free (offer_availability). Only counts and names
    of sources are returned, never anyone's calendar details. Pass the member_ids from
    resolve_participants (or just the current user for a solo plan). It covers the next 7 days and the plan's own
    day; with `date` (the day as the person said it, or YYYY-MM-DD), only that day, up to 90 days ahead.
    """
    from datetime import date as _date_cls
    day, asked = _day(config, date)
    if asked:
        return asked
    user_id, chat_id = current_ids(config)
    _, venue_tz = current_timezones(config)
    ids = member_ids or [user_id]
    result = availability_store.for_plan(chat_id, ids, venue_tz, plan_id=current_plan_ref(config),
                                         day=_date_cls.fromisoformat(day) if day else None)
    src = result["sources"]
    return {
        # named by what they rest on: "free" only where a calendar or entered times show it (common_free_windows was
        # also used for usual times, and the agent said "you're all free")
        _windows_key(result["based_on"]): [w["label"] for w in result["windows"]],
        # how many people each source covers, not who (the names said whose data comes from where); who to ask is
        # in check_with, by name, because asking them is the action
        "people_by_source": {"calendar": len(src["calendar"]), "entered_times": len(src["slots"]),
                             "usual_times": len(src["preferred_times"]), "nothing": len(src["none"])},
        "proposed_times": [{"label": p["label"],
                            **({"free": p["free"], "of": p["of"]} if p["of"] else {}),
                            **({"fits_usual_times": p["fits_usual_times"], "of_usual": p["of_usual"]}
                               if p["of_usual"] else {})} for p in result["proposals"]],
        "based_on": result["based_on"],          # calendars | calendars and usual times | usual times only | nothing yet
        "note": result["note"],
        **({"usual_times": "Usual times are what people usually prefer, not their calendar: they say nothing about "
                           "whether anyone is free or busy, and one person's are never repeated."}
           if src["preferred_times"] else {}),
        **({"check_with": result["check_with"],
            "check_with_note": "No calendar connected, and this time isn't known to work for them: they are the ones "
                               "to check with (in a group chat, by name; in a private chat, the organizer checks with "
                               "them). They can give their free times (offer_availability)."} if result["check_with"] else {}),
    }


def _windows_key(based_on: str) -> str:
    """The name of the common times, by what they rest on."""
    if based_on == "usual times only":
        return "within_usual_times"
    if "usual times" in based_on:
        return "common_windows"
    return "common_free_windows"


@tool
def offer_availability(date: str, start_time: str, end_time: str, config: RunnableConfig = None) -> dict:
    """Record that the speaker is free on `date` (the day as the person said it ("Friday", "next Friday", "tomorrow", "the 24th") or YYYY-MM-DD) from `start_time` to `end_time`
    ("1pm", "17:00") for this plan — for someone whose calendar isn't connected saying
    "I'm free Sunday afternoon". It adds to what they offered before. Only the group-level
    result is ever shared, never what one person offered.
    """
    date, asked = _day(config, date, start_time)
    if asked:
        return asked
    from app.services.time_text import to_clock
    user_id, chat_id = current_ids(config)
    _, venue_tz = current_timezones(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"saved": False, "message": "There is no plan in this chat yet."}
    t0, t1 = to_clock(start_time), to_clock(end_time)
    if not date or not t0 or not t1:
        return {"saved": False, "message": "I need a date and a start and end time."}
    try:
        slots = availability_store.my_slots(plan_id, user_id) + [{"start_at": f"{date}T{t0}", "end_at": f"{date}T{t1}"}]
        return {"saved": True, **availability_store.set_slots(plan_id, user_id, slots)}
    except PlanActionError as exc:
        return {"saved": False, "message": exc.message}


# ── 3. Search venues ─────────────────────────────────────────────────────────
@tool
def search_places(
    name: Optional[str] = None,
    cuisine: Optional[str] = None,
    vibe: Optional[str] = None,
    dietary: Optional[list] = None,
    area: Optional[str] = None,
    kind: Optional[str] = None,
    config: RunnableConfig = None,
) -> dict:
    """Search Google Places in Chicago (returns up to 5), with no table check: a specific place by `name`, or places
    that aren't restaurants with `kind` ("bowling alley", "museum", "karaoke bar", "park", "comedy club"). For NEW
    restaurant or bar suggestions use scout_venues instead (it also ranks them and checks tables). Pass the kind of
    place in `kind`, never in `cuisine` or `vibe` ("bowling" as a cuisine searched "bowling restaurants").

    `area` narrows it to a neighborhood ("River North", "South Loop"): pass the plan block's area whenever the
    plan has one, so the places are near where the group wants to be.

    If the user asks for a SPECIFIC restaurant BY NAME (e.g. "Rose Mary",
    "book Alinea"), pass that in `name` — this looks the place up directly. Google
    Places matches partial/misspelled names, so pass the name as the user typed it.

    Otherwise keep it BROAD: only pass `cuisine` if the user actually named one —
    leaving it off lets ranking consider everyone's full range of cuisines. Always
    pass every dietary need in `dietary` (e.g. ["vegan"]) so the candidate pool
    fits. `vibe` is an optional atmosphere word (cozy, lively, upscale…).

    The city is always Chicago for this pilot — you never need to ask or pass it.

    What it finds is saved on the plan as options (vote buttons and an `option_id` each), so a named place or a
    bowling alley is one call; a name lookup saves only the best match.
    """
    query = _restaurant_query(name, cuisine, vibe, dietary, area, kind)
    results = _find_places(query)
    if results is None:
        return {"query": query, "status": "search_unavailable", "count": 0, "venues": [], "message": SEARCH_DOWN,
                **_kept_when_search_fails(config, None if name else area)}
    _remember_searched(config, results)
    user_id, chat_id = current_ids(config)
    # one call instead of search then rank (batch 4d): Google's best match for a name, else ranked for the group
    wanted = {"cuisines": [], "avoid": [], "budget_target": None, "dietary": _plan_dietary(config, chat_id, dietary)}
    found = results[:1] if name else score_and_rank(results, wanted)
    venues = _as_options(config, chat_id, user_id, found, None if name else area)
    saved = _adopt_plan_facts(config, chat_id, user_id, area=None if name else area)
    return {"query": query, "city": "Chicago", "count": len(venues), "venues": venues,
            **({"saved_on_plan": saved} if saved else {})}


SEARCH_DOWN = "The place search isn't answering right now: no places were found, and none are made up."


def _kept_when_search_fails(config, area=None, date=None, time_of_day=None) -> dict:
    """What the person said with a search (the area, the day and time) is saved even when Places is down: it was only
    saved after a successful search, so "dinner Friday 7pm in West Loop" was lost along with the places (batch 6b
    run). Starts the plan for it, as set_plan_time does."""
    if not (area or (date and time_of_day)):
        return {}
    user_id, chat_id = current_ids(config)
    if not plan_store.open_plan_id(chat_id, user_id, current_plan_ref(config), lambda pid: bind_plan(config, pid)):
        return {}
    saved = _adopt_plan_facts(config, chat_id, user_id, area=area, date=date, time_of_day=time_of_day)
    return {"saved_on_plan": saved} if saved else {}


def _find_places(query: str, max_results: int = 5) -> list | None:
    """Google Places, for both search tools. None when it fails (an error or a timeout): a fact for the model, never
    a crashed run (a Places outage used to end the turn with "Sorry, I couldn't finish that")."""
    try:
        return _places.search_restaurants(query=query, city="Chicago", max_results=max_results)
    except Exception:
        log.warning("place search failed for %r", query, exc_info=True)
        return None


_SAID_A_TIME = re.compile(r"\b(\d{1,2}(:\d{2})?\s*(am|pm)|\d{1,2}:\d{2}|at\s+\d{1,2}|noon|midnight|breakfast|brunch|lunch|"
                         r"dinner|supper|morning|afternoon|evening|tonight|night)\b", re.I)


def said_a_time(run: dict) -> bool:
    """Whether the person's own message in this run names a time ("8pm", "at 8", "7:30", "lunch", "evening"). A plan's
    time is only ever saved from their words, never from a time the model picked (found by the scenario runner:
    "let's do something Friday at my place" got a 7 PM nobody said)."""
    text = run.get("user_message") or ""
    return bool(_SAID_A_TIME.search(text) or re.fullmatch(r"\s*\d{1,2}(:\d{2})?\s*\.?\s*", text))   # "8" answering "what time?"


def said_area(run: dict, area: str) -> bool:
    """Whether the person's own message in this run names this area ("find us somewhere downtown" -> "downtown")."""
    words = re.sub(r"\s+", " ", (area or "").strip().lower())
    return bool(words) and re.search(rf"\b{re.escape(words)}\b", (run.get("user_message") or "").lower()) is not None


def said_a_time_here(config) -> bool:
    """said_a_time for this run, or: their message only picks a day ("the 30th", answering "this Friday the 23rd, or
    the 30th?") and their own previous message in this chat named the time ("dinner next Friday at 8pm"). The time is
    still theirs; SeatAll only asked which day."""
    from app.services import clock
    from app.services.time_text import resolve_day
    run = run_state(config)
    if said_a_time(run):
        return True
    user_tz, _ = current_timezones(config)
    if resolve_day(run.get("user_message") or "", clock.today_in(user_tz))[0] != "date":
        return False
    earlier = _previous_words(config)
    return bool(earlier) and said_a_time({"user_message": earlier})


def _previous_words(config) -> str | None:
    """The sender's own message before this one in this chat (never anyone else's)."""
    from app.db.models import Message
    from app.persistence.messages import _uuid, resolve_conversation
    user_id, chat_id = current_ids(config)
    now = (run_state(config).get("user_message") or "").strip()
    try:
        with session_scope() as s:
            conv = resolve_conversation(s, chat_id, user_id)
            uid = _uuid(user_id)
            if conv is None or uid is None:
                return None
            texts = list(s.scalars(select(Message.text).where(
                Message.conversation_id == conv, Message.sender_type == "user", Message.sender_user_id == uid)
                .order_by(Message.id.desc()).limit(2)))
    except Exception:
        log.warning("could not read the previous message (chat=%s)", chat_id, exc_info=True)
        return None
    if texts and (texts[0] or "").strip() == now:          # this message may already be saved
        texts = texts[1:]
    return texts[0] if texts else None


def _adopt_plan_facts(config, chat_id: str, user_id: str, area: str | None = None, date: str | None = None,
                      time_of_day: str | None = None) -> dict:
    """One request, one tool: "find us somewhere downtown Friday at 8" is a search, and it also tells the plan its
    area and time. The search saves them when the plan doesn't have them yet, with the plan's rules (the area: anyone
    in the plan; the time: the organizer, a future time). An area the person NAMED in this message replaces the plan's
    ("find us somewhere downtown" on a West Loop plan): it is the only way the agent sets an area, so naming one is a
    single step (set_plan_area was a separate save, and the agent stopped after it: "I'll look for places downtown").
    An area the model only passed along (the group's usual one) never overwrites; neither does a time.
    Returns what it saved, for the agent to mention."""
    from app.db.models import Plan
    from app.persistence.messages import _uuid
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {}
    with session_scope() as s:
        plan = s.get(Plan, _uuid(plan_id))
        has_area, has_time = bool(plan and plan.area_preference), bool(plan and plan.start_at)
    saved = {}
    if area and area.strip() and (not has_area or said_area(run_state(config), area)):
        try:
            if plan_edits.set_area(plan_id, user_id, area).get("changed"):
                saved["area"] = area.strip()
        except PlanActionError:
            pass
    if date and time_of_day and not has_time and said_a_time_here(config) and _not_organizer(plan_id, user_id) is None:
        _, venue_tz = current_timezones(config)
        try:
            saved["time"] = plan_edits.set_first_time(plan_id, user_id, _when(date, time_of_day, venue_tz, plan_id))["when"]
        except PlanActionError:
            pass
    return saved


def _restaurant_query(name=None, cuisine=None, vibe=None, dietary=None, area=None, kind=None) -> str:
    """The Places text query: the name for a named venue, else cuisine, vibe and the area. Dietary needs are NOT in
    the query: "vegan friendly" narrowed the results to vegan-focused places, while a vegan eats well at most places
    with vegan options. The ranking scores them instead (consensus: vegetarian options up, steakhouses and BBQ down)."""
    if name:
        return name                     # named-venue lookup: let the name drive the query so Places can match it
    parts = [p for p in (cuisine, vibe) if p]
    parts.append((kind or "").strip() or "restaurants")       # "bowling alley", "museum"; restaurants by default
    if area and area.strip():
        parts.append(f"in {area.strip()}")
    return " ".join(parts)


def _venue_key(name) -> str:
    return " ".join(str(name or "").lower().split())


def _remember_searched(config, venues: list) -> None:
    """Keep what Google returned for this run, so ranking uses it rather than the model's copy."""
    seen = run_state(config).setdefault("searched", {})
    for v in venues or []:
        if v.get("place_id"):
            seen[v["place_id"]] = v
        if v.get("name"):
            seen[_venue_key(v["name"])] = v


def _complete_venues(config, chat_id: str, venues: list) -> list:
    """The venues the model passed to rank_venues, filled back in from trusted data.

    The model re-types venue dicts and sometimes drops fields: once it kept only name, rating and price for
    Bar La Rue, so the card had no address and, with no place_id, it was never saved as an option (nobody could
    vote for or book it). Each venue is matched by place_id, else by name, against (1) this run's search results,
    (2) the plan's saved options, and, only if the place_id is still missing, (3) one lookup by name, accepted
    only when Google returns the same name. Known fields win over the model's copy."""
    from app.db.models import PlanOption
    from app.persistence.messages import _uuid
    searched = run_state(config).get("searched", {})
    saved = {}
    plan_id = _plan_id_or_none(config, chat_id)
    if plan_id:
        with session_scope() as s:
            for o in s.scalars(select(PlanOption).where(PlanOption.plan_id == _uuid(plan_id))):
                snap = {**(o.snapshot or {}), "place_id": o.external_id, "name": o.name}
                saved[o.external_id] = saved[_venue_key(o.name)] = snap
    out = []
    for v in venues or []:
        v = dict(v or {})
        known = (searched.get(v.get("place_id")) or searched.get(_venue_key(v.get("name")))
                 or saved.get(v.get("place_id")) or saved.get(_venue_key(v.get("name"))))
        if known is None and not v.get("place_id") and v.get("name"):
            found = _find_places(v["name"], max_results=1)
            if found and _venue_key(found[0].get("name")) == _venue_key(v["name"]):
                known = found[0]
        out.append({**v, **{k: val for k, val in (known or {}).items() if val not in (None, "")}})
    return out


# ── 4. Rank venues by group fit ──────────────────────────────────────────────
@tool
def rank_venues(
    venues: Optional[list] = None,
    cuisines: Optional[list] = None,
    dietary: Optional[list] = None,
    avoid: Optional[list] = None,
    budget_target: Optional[int] = None,
    budget_tier: Optional[int] = None,
    config: RunnableConfig = None,
) -> dict:
    """Re-order the plan's places 0–100 by how well they fit the group (after the budget or who's coming changed).

    Leave `venues` out to re-rank the places already saved on the plan (search_places and scout_venues save them);
    pass `venues` only for places that aren't saved yet. Pass what the group wants: `cuisines`
    (everyone's, ranked is fine), `dietary` needs (UNION across the group), things
    to `avoid`, and a budget: `budget_tier` (1–4: the plan block's Budget line when the plan has one, else
    resolve_participants' budget.tier) or a `budget_target` in dollars per person. Returns venues ordered best-first
    with a `group_match_score`, human-readable `match_reasons` and an `option_id` for each.
    """
    user_id, chat_id = current_ids(config)
    wanted = {
        "cuisines": [str(c).lower() for c in (cuisines or [])],
        "dietary": _plan_dietary(config, chat_id, dietary),
        "avoid": [str(a).lower() for a in (avoid or [])],
        "budget_target": budget_target or {1: 15, 2: 35, 3: 60, 4: 100}.get(budget_tier),
    }
    if not venues:
        venues = _saved_venues(config, chat_id)
        if not venues:
            return {"count": 0, "ranked_venues": [], "message": "The plan has no places yet: find some first."}
    ranked = score_and_rank(_complete_venues(config, chat_id, venues), wanted)
    ranked = plan_store.record_options(chat_id, user_id, ranked, current_plan_ref(config),
                                       lambda pid: bind_plan(config, pid))  # adds `option_id` to each venue
    return {"count": len(ranked), "ranked_venues": ranked}


# ── 4b. Venue Scout: search + rank + check tables, before anyone votes (S24d) ─────
@tool
def scout_venues(
    cuisine: Optional[str] = None,
    vibe: Optional[str] = None,
    dietary: Optional[list] = None,
    area: Optional[str] = None,
    cuisines: Optional[list] = None,
    avoid: Optional[list] = None,
    budget_tier: Optional[int] = None,
    date: Optional[str] = None,
    time_of_day: Optional[str] = None,
    party_size: Optional[int] = None,
    kind: Optional[str] = None,
    config: RunnableConfig = None,
) -> dict:
    """New restaurant or bar suggestions, checked for a table: searches Google Places, ranks the places for the
    group and checks the top ones at the booking service, then returns the best 2–3. Read `status` and each
    venue's `availability`: a table is only there when they say so ("unknown" means it could not be checked).
    With `area`, a `date` and a `time_of_day`, it also saves them on a plan that has none yet (`saved_on_plan`).

    Pass what you'd pass search_places (`cuisine` only if someone named one, every `dietary` need, `vibe`,
    `area`) and rank_venues (everyone's `cuisines`, `avoid`, `budget_tier`). `date` (the day as the person said it ("Friday", "next Friday", "tomorrow", "the 24th") or YYYY-MM-DD), `time_of_day`
    ("19:00", "7pm", "dinner") and `party_size` default to the plan's. `kind` is the kind of place when it isn't a
    restaurant ("bar", "wine bar", "cocktail bar"); restaurants by default. Each venue comes back with an `option_id`
    and an `availability` note for you (the open times; never put times on the cards). `status`:
      - "ok"                    — these can seat the group (a table near the time first, then other times).
      - "only_other_times"      — none has a table near the time asked; each `availability` lists the times it has.
      - "none_available"        — none of the top places can seat the group that day (`dropped` says why):
                                  suggest another day, time or area, or splitting the group.
      - "availability_unknown"  — the booking system didn't answer: ranked places, tables NOT checked. Say so.
      - "not_checked"           — no date or party size yet: ranked places; ask for them before anyone books.
      - "no_results"            — the search found nothing.
    It never holds, books or votes: the user picks, then check_table_availability and book_reservation as usual.
    For a venue the user named, use search_places with `name` instead.
    """
    date, asked = _day(config, date, time_of_day)
    if asked:
        return asked
    from app.agents import decisions
    from app.services import venue_scout
    from app.services.time_text import to_clock
    user_id, chat_id = current_ids(config)
    query = _restaurant_query(None, cuisine, vibe, dietary, area, kind)
    with decisions.timed() as t:
        results = _find_places(query)
        if results is None:
            return {"status": "search_unavailable", "count": 0, "venues": [], "message": SEARCH_DOWN,
                    **_kept_when_search_fails(config, area, date, time_of_day)}
        _remember_searched(config, results)
        plan_date, plan_time, plan_party = _plan_when(chat_id, current_plan_ref(config))
        day = date or plan_date
        want = to_clock(time_of_day) if time_of_day else plan_time
        party = party_size or plan_party
        wanted = {"cuisines": [str(c).lower() for c in (cuisines or [])],
                  "dietary": _plan_dietary(config, chat_id, dietary),
                  "avoid": [str(a).lower() for a in (avoid or [])],
                  "budget_target": {1: 15, 2: 35, 3: 60, 4: 100}.get(budget_tier)}
        found = venue_scout.scout(results, wanted, day, party, want)
        venues = _as_options(config, chat_id, user_id, found.venues, area)
        saved = _adopt_plan_facts(config, chat_id, user_id, area=area, date=day if date else None,
                                  time_of_day=want if time_of_day else None)
    decisions.log_decision(
        "scout", plan_id=_plan_id_or_none(config, chat_id), conversation_id=chat_id, user_id=user_id,
        input_summary=query, route=found.status, latency_ms=t["ms"],
        output={"date": day, "time": want, "party_size": party, "searched": len(results), "checked": found.checked,
                "dropped": found.dropped, "shown": [v.get("name") for v in venues]})
    hint = {"none_available": "No place among the top ones can seat the group that day; say why and offer another "
                              "day, time or area.",
            "only_other_times": f"None of these has a table near {want}; offer the times each one has.",
            "availability_unknown": "The booking system didn't answer: tables were NOT checked. Say so plainly.",
            "not_checked": "No date or party size yet, so tables were not checked: ask before anyone books.",
            "no_results": "The search found nothing: try a broader search or another area.",
            "no_tables_to_check": "None of these is a restaurant, so no table was checked and none is free or "
                                  "full: help them choose, and say they book on the venue's site (search_places "
                                  "with `kind` finds places that aren't restaurants)."}.get(found.status)
    for v in venues:                                   # the card says "Table for 4 …"
        if isinstance(v.get("table_check"), dict):
            v["table_check"]["party"] = party
    return {"status": found.status, "date": day, "time": want, "party_size": party, "count": len(venues),
            "venues": venues, "dropped": found.dropped, "checked": found.checked, **({"message": hint} if hint else {}),
            **({"saved_on_plan": saved} if saved else {})}


AVAILABILITY_KEYS = ("availability", "availability_status", "max_party", "cancellation_policy", "table_check")


def _as_options(config, chat_id: str, user_id: str, venues: list, area: str | None = None) -> list:
    """Save the venues the scout kept as plan options (so they get vote buttons and an option_id); the availability
    note stays out of the saved option, since it goes stale. `area` is the one searched, kept on each option."""
    if not venues:
        return []
    clean = [{**{k: v for k, v in venue.items() if k not in AVAILABILITY_KEYS}, **({"found_for_area": area} if area else {})}
             for venue in venues]
    saved = plan_store.record_options(chat_id, user_id, clean, current_plan_ref(config), lambda pid: bind_plan(config, pid))
    ids = {v.get("place_id"): v.get("option_id") for v in saved}
    return [{**venue, "option_id": ids.get(venue.get("place_id"))} for venue in venues]


def _plan_when(chat_id: str, plan_ref: str | None) -> tuple[str | None, str | None, int | None]:
    """The plan's local date (YYYY-MM-DD), local time (HH:MM) and party size, where known."""
    from zoneinfo import ZoneInfo
    from app.persistence.plans import current_plan
    with session_scope() as s:
        plan = current_plan(s, chat_id, plan_ref)
        if plan is None:
            return None, None, None
        party = plan.party_size
        if not plan.start_at:
            return None, None, party
        local = plan.start_at.astimezone(ZoneInfo(plan.timezone or "America/Chicago"))
        return local.date().isoformat(), local.strftime("%H:%M"), party


# ── 4c. Weather (S24e): the National Weather Service's facts, the agent only phrases them ───────────────────
@tool
def check_weather(
    option_id: Optional[str] = None,
    date: Optional[str] = None,
    time_of_day: Optional[str] = None,
    hours: int = 2,
    config: RunnableConfig = None,
) -> dict:
    """The forecast for the plan's place and time, from the National Weather Service, and whether it matters.

    `option_id` is a ranked venue (default: the plan's chosen or booked one, else downtown Chicago). `date`
    (the day as the person said it ("Friday", "next Friday", "tomorrow", "the 24th") or YYYY-MM-DD) and `time_of_day` default to the plan's; `hours` is how long the outing lasts. It returns the
    `risk` (none | rain | wind | cold | heat), `summary`, temperatures, chance of rain and wind, and
    `outdoor_exposed` with the reasons (outdoor seating, a rooftop, a park). `mention` is true only when there is
    a risk AND the plan is exposed: otherwise don't bring the weather up unless someone asked. `status`
    too_far_ahead (beyond about a week) or unknown (the service didn't answer): say so, never guess the weather.
    """
    date, asked = _day(config, date, time_of_day)
    if asked:
        return asked
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo
    from app.agents import decisions, routing
    from app.services import weather
    from app.services.time_text import to_clock
    user_id, chat_id = current_ids(config)
    plan_ref = current_plan_ref(config)
    venue, plan_id = _weather_venue(chat_id, plan_ref, option_id)
    if option_id and venue is None:          # quietly forecasting downtown for an unknown option read as that venue's
        return {"status": "unknown_option", "message": "That option_id isn't one of this plan's options; use an "
                                                        "option_id from the plan block, or leave it out."}
    plan_date, plan_time, _ = _plan_when(chat_id, plan_ref)
    day, clock = date or plan_date, (to_clock(time_of_day) if time_of_day else plan_time)
    if not day or not clock:
        return {"status": "needs_time", "message": "I need the day and time of the outing to check the weather."}
    tz = ZoneInfo("America/Chicago")
    try:
        start = _dt.fromisoformat(f"{day}T{clock}").replace(tzinfo=tz)
    except ValueError:
        return {"status": "needs_time", "message": "I need a day and a time to check the weather."}
    activity = routing._history(plan_id, chat_id).activity if (plan_id or chat_id) else None
    exposed, reasons = weather.exposure(venue, activity)
    with decisions.timed() as t:
        f = weather.forecast(start, (venue or {}).get("lat"), (venue or {}).get("lng"), max(1, min(int(hours or 2), 8)))
    mention = f.status == "ok" and f.risk != "none" and exposed
    decisions.log_decision(
        "weather", plan_id=plan_id, conversation_id=chat_id, user_id=user_id,
        input_summary=f"{(venue or {}).get('name') or 'downtown Chicago'} {day} {clock}", route=f.status,
        latency_ms=t["ms"], output={**f.as_dict(), "outdoor_exposed": exposed, "reasons": reasons, "mention": mention})
    hint = {"too_far_ahead": "The forecast doesn't reach that far (about a week): say so, don't guess.",
            "unknown": "The weather service didn't answer: say you couldn't check, don't guess.",
            "past": "That time has already passed."}.get(f.status)
    return {**f.as_dict(), "when": f"{day} {clock} Chicago", "venue_name": (venue or {}).get("name") or "downtown Chicago",
            "outdoor_exposed": exposed, "exposure_reasons": reasons, "mention": mention,
            # the weather miss in every comparison: "70% rain, outdoor seating… I can look for an indoor option" and
            # the turn ended; the forecast is a fact, the search is the step after it
            **({"next_step": "an indoor place is one scout_venues call (search_places with `kind` for a non-restaurant); "
                             "when they asked for a backup, that call comes next, in this turn"} if mention else {}),
            **({"message": hint} if hint else {})}


def _weather_venue(chat_id: str, plan_ref: str | None, option_id: str | None) -> tuple[dict | None, str | None]:
    """The plan's venue to forecast for (weather.plan_venue) and the plan's id."""
    from app.persistence.plans import current_plan
    from app.services import weather
    with session_scope() as s:
        plan = current_plan(s, chat_id, plan_ref)
        if plan is None:
            return None, None
        return weather.plan_venue(s, plan, option_id), str(plan.id)


# ── 5. Check table availability (demo booking provider) ──────────────────────
@tool
def check_table_availability(
    option_id: str,
    date: Optional[str] = None,
    time_of_day: Optional[str] = None,
    party_size: Optional[int] = None,
    config: RunnableConfig = None,
) -> dict:
    """Check whether a ranked venue has a table for this date/time/party size.

    `option_id` is the id rank_venues returned for the venue the user picked —
    never a venue you wrote yourself. Call this AFTER the user picked a venue and
    a time, BEFORE booking. It returns a `status`:
      - "available"       — the table is open at `time`, the real seating (it can
                            differ a little from the time asked, `asked`); you may
                            proceed to book_reservation.
      - "no_table_at_time" — no table at that time; use `alternatives` (HH:MM times
                            that ARE open) to propose other times, or suggest another
                            venue, then re-check.
      - "needs_time"      — no time was given; `alternatives` lists the open times.
      - "party_over_max"  — the group is larger than the venue seats (`max_party`).
      - "no_tables_that_day" — no open table that day (full or closed: the booking
                            system doesn't say which); pick another day/venue.
      - "timeout"         — the booking system didn't respond; tell the user and
                            offer to retry.
    `cancellation_policy` (if any) is a late-cancellation fee to mention before booking.
    This only checks; it does not hold a table.
    """
    date, asked = _day(config, date, time_of_day)
    if asked:
        return asked
    user_id, chat_id = current_ids(config)
    out = booking_flow.check_table(chat_id, option_id, date, time_of_day, party_size, current_plan_ref(config))
    saved = _adopt_plan_facts(config, chat_id, user_id, date=date, time_of_day=time_of_day) if date and time_of_day else {}
    return {**out, **({"saved_on_plan": saved} if saved else {})}


# ── 6. Book (GUARDED) ────────────────────────────────────────────────────────
@tool
def book_reservation(
    option_id: Optional[str] = None,
    date: Optional[str] = None,
    time_of_day: Optional[str] = None,
    party_size: Optional[int] = None,
    phone: Optional[str] = None,
    config: RunnableConfig = None,
) -> dict:
    """Book the chosen venue (GUARDED — the server decides, not you).

    `option_id` is the id rank_venues returned for the venue the user picked. Leave it out for "book it" /
    "the one we picked": the server books the group's pick (most votes), or says the vote is tied. Date and time
    default to the plan's own when it has them; if it has none, the answer says what to do next. It refuses unless:
    the caller is the plan's organizer; date, time and party size are known; a mobile `phone` is
    known (ask for it if the tool says it's missing); and the table is really open.

    It never books on the first call. Once everything checks out it returns `needs_confirmation`
    with a summary of the exact booking (venue, day, time, party, and the cancellation fee if there
    is one). On the organizer's OWN go-ahead in their next message, calling it again books exactly
    what was proposed (no need to repeat the details); an unclear reply, a change, or an old proposal starts
    over with a new summary. The summary may end with
    "Heads up: ..." (people who haven't answered, or votes that went to another option): always pass it on
    word for word, because the organizer decides knowing that; if those facts change before the yes, a new
    summary comes back instead of a booking. When it refuses it
    says why (and `alternatives` for a full time): fix that and retry. Never say something is
    booked unless it returned booked=true.
    """
    user_id, chat_id = current_ids(config)
    _, venue_tz = current_timezones(config)
    plan_ref = _plan_id_or_none(config, chat_id)
    stored = _stored(config, plan_ref, user_id, "book") if plan_ref else None
    if stored:
        # their yes is to this exact booking: carry it out, whatever details the model passed this time (it had to
        # rebuild them from a trimmed history, and an "issue with the option ID" was the result)
        option_id, date, time_of_day = stored["option"], stored["date"], stored["time"]
        party_size, phone = stored["party_size"], stored.get("phone") or phone
    else:
        date, asked = _day(config, date, time_of_day)
        if asked:
            return asked
    if not option_id or not date or not time_of_day:
        picked = _plan_pick_and_time(chat_id, current_plan_ref(config))
        if not option_id:                     # "book it": the group's pick, never a guess
            if picked["pick"]["status"] != "picked":
                tied = [o["name"] for o in picked["pick"]["leading"]]
                return {"booked": False, "reason": "needs_option", "options_tied": tied,
                        "message": ("The vote is tied between " + " and ".join(tied) + ": ask the organizer which one."
                                    if tied else "Nobody has voted yet: ask which option to book.")}
            option_id = picked["pick"]["option_id"]
        date = date or picked["date"]
        time_of_day = time_of_day or picked["time"]
    out = booking_flow.book(chat_id, user_id, option_id, date, time_of_day, party_size,
                            False, False, phone, venue_tz, current_plan_ref(config),
                            gate=lambda plan_pk, summary, params: _propose_or_go(config, plan_pk, user_id, "book", params, summary))
    if out.get("reason") == "missing_required_slots" and {"date", "time_of_day"} & set(out.get("missing") or []):
        out["next"] = ("The plan has no day and time yet. Call check_availability for the people in the plan and propose "
                       "the common time(s); if nobody's times are known, ask the group which day and time suit them.")
    return out


def _plan_pick_and_time(chat_id: str, plan_ref: Optional[str]) -> dict:
    """The group's pick (plan_status.group_pick) and the plan's own date / time on the venue's clock, if set."""
    from zoneinfo import ZoneInfo
    from app.persistence import votes
    with session_scope() as s:
        plan = plan_store.current_plan(s, chat_id, plan_ref)
        if plan is None:
            return {"pick": {"status": "none", "leading": []}, "date": None, "time": None}
        local = plan.start_at.astimezone(ZoneInfo(plan.timezone)) if plan.start_at else None
        return {"pick": plan_status.group_pick(votes.summary(s, plan)),
                "date": local.date().isoformat() if local else None, "time": local.strftime("%H:%M") if local else None}


# ── 7. Remember a stated preference ──────────────────────────────────────────
@tool
def remember_preference(
    kind: str,
    field: str,
    values: list,
    about: Optional[str] = None,
    quote: str = "",
    config: RunnableConfig = None,
) -> dict:
    """Save a preference someone just stated in chat. Call it whenever a person tells
    you something about what they like, dislike or can eat — then carry on planning.

      - kind: "permanent" — a clear, lasting statement about the SPEAKER ("I hate sushi",
        "I'm vegetarian"): saved to their profile now. "one_off" — only for this outing
        ("not sushi tonight"): this plan only. "unclear" — vague or aspirational ("I'm
        trying to eat less meat"): it becomes a suggestion the person can accept.
      - field: dietary | cuisines_like | cuisines_dislike | vibes | budget_tier (budget_tier only for a lasting
        statement about the speaker; a price for this outing is the plan's budget: set_plan_budget).
        dietary = medical/ethical needs only: vegetarian, vegan, gluten_free, halal, kosher,
        dairy_free, pescatarian. Everything else about food goes in cuisines_like /
        cuisines_dislike — cuisines, dishes and food styles alike ("sushi", "spicy food",
        "mushrooms", "Thai"). So "hates spicy food" is cuisines_dislike ["spicy food"].
      - values: what was said, e.g. ["sushi"]; budget_tier as ["2"] or ["$$"].
      - about: the first name of ANOTHER person in the plan when the speaker is talking
        about them ("Jen hates mushrooms" -> about="Jen"). That only ever applies to this
        plan and never changes Jen's profile; leave it out when speaking about themselves.
      - quote: the words the person used.
    The speaker is known from the chat — never pass a user id.
    """
    user_id, chat_id = current_ids(config)
    if field == "budget_tier" and (kind != "permanent" or about):
        # a price for this outing is the plan's budget, for everyone (one tool for it, batch 4c), never one person's
        try:
            tier = prefs_memory._clean("budget_tier", values)
        except prefs_memory.PreferenceError as exc:
            return {"saved": False, "message": str(exc)}
        return {**set_plan_budget.func(tier=tier, config=config), "saved_as": "the plan's budget"}
    return prefs_memory.record(chat_id, user_id, kind, field, values, about, quote,
                               current_plan_ref(config), lambda pid: bind_plan(config, pid))


# ── 8. Recall long-term notes ────────────────────────────────────────────────
@tool
def recall_memory(query: str = "", config: RunnableConfig = None) -> dict:
    """Look up what SeatAll has learned about this group and the people in this plan
    (habits, past favourite places, things to skip). Call it once after
    resolve_participants, before searching, with a short description of the outing as
    `query` ("birthday dinner", "Friday brunch"). Treat the results as soft hints: stated
    preferences and what people say now always win. Use them in aggregate — never say
    who a note is about, and never quote it as one person's private information.
    `group_habits` (a group plan) says how often the group meets, the kinds of outing it
    usually goes on, how long ago it last went out and where (`last_places`, newest first):
    use it to suggest ("you usually do bowling", "same as last time: Aba?") never to decide. `people_lean` counts may include `does:<activity>`.
    """
    user_id, chat_id = current_ids(config)
    return notes_memory.recall_for_plan(chat_id, user_id, query, current_plan_ref(config))


# ── 9. RSVP ───────────────────────────────────────────────────────────────────
@tool
def set_my_rsvp(status: str, config: RunnableConfig = None) -> dict:
    """Record the speaker's answer to the current plan: "accepted" for "I'm in", "declined"
    for "I can't make it" (and no alternative offered), "pending" if they take it back.
    If they say they can't make it but propose another time or place, do NOT decline —
    that is a suggestion (suggest_change). The speaker is known from the chat. A declined
    person stays on the plan but their preferences stop shaping the venue ranking.
    """
    user_id, chat_id = current_ids(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"saved": False, "message": "There is no plan in this chat yet."}
    try:
        return {"saved": True, **rsvp_store.set_rsvp(plan_id, user_id, status)}
    except PlanActionError as exc:
        return {"saved": False, "message": exc.message}


# ── 9b. Where the group decision stands ──────────────────────────────────────
@tool
def get_plan_status(config: RunnableConfig = None) -> dict:
    """Where the current plan's group decision stands, read from the database now: RSVP counts and
    who hasn't answered, vote counts per option, who hasn't voted, the leading option (several on a
    tie), open suggestions, any booking, `blocks_booking` (no_options, no_time: a booking needs a place and a
    time; no_votes: nobody has voted yet) and `open_items` (pending_rsvps, votes_missing, vote_tie, open_suggestions:
    worth mentioning; the organizer may still book the top choice). `vote_rule` says how votes decide what can be
    booked. `rsvp.participants` counts everyone on the plan.
    Call it before nudging people or telling the group how things stand. Report in aggregate
    ("3 of 5 are in, 1 hasn't voted"); never say which option a particular person voted for.
    """
    user_id, chat_id = current_ids(config)
    return plan_status.status_for(chat_id, user_id, current_plan_ref(config))


# ── 9b2. Remind to vote (the button's action, from the chat) ───────────────────
# "remind everyone", "nudge the others", "ping them", "ask the others to vote"; not "I vote for Alpha"
_ASKS_TO_REMIND = re.compile(r"\b(remind\w*|nudge\w*|ping|poke|chase)\b|\b(tell|ask|get)\b[^.?!]{0,30}\bto vote\b", re.I)


@tool
def remind_to_vote(config: RunnableConfig = None) -> dict:
    """Send the "Remind to vote" alert, the same as the app's button (ORGANIZER ONLY, and only when they ask for it
    in this message: "remind everyone to vote", "nudge the others"). Everyone in the plan who hasn't voted gets a bell
    alert, the chat gets one line with counts only (never who), at most once an hour. Returns how many were reminded.
    """
    from app.persistence import votes as vote_store
    user_id, chat_id = current_ids(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"done": False, "message": "There is no plan in this chat yet."}
    refused = _not_organizer(plan_id, user_id)
    if refused:
        return {**refused, "message": "Only the organizer sends vote reminders (the Remind to vote button)."}
    if not _ASKS_TO_REMIND.search(run_state(config).get("user_message") or ""):
        # never on the agent's own initiative: a reminder goes to people's bells
        return {"done": False, "message": "Not sent: the organizer didn't ask for a reminder in this message."}
    try:
        out = vote_store.remind_to_vote(plan_id, user_id)
    except vote_store.VoteError as exc:
        return {"done": False, "reason": exc.kind, "message": exc.message}
    return {"done": True, **out}


# ── 9c. Vote ──────────────────────────────────────────────────────────────────
@tool
def cast_my_vote(option_id: str, config: RunnableConfig = None) -> dict:
    """Record the SPEAKER's own vote for one of the plan's options (`option_id` from the plan block or
    rank_venues). One vote per person; voting again moves it. Use it only when the person in the message
    addressed to you picks an option for themselves ("I vote Alpha", "Beta for me"); never for what
    someone else said they want, and never because the chat seems to agree. The voter is always the
    speaker, known from the chat, and the group sees a vote card. The organizer votes like anyone, at any time. To
    book, the place needs at least one vote and must be the top choice (a tie for the top is fine).
    """
    user_id, chat_id = current_ids(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"voted": False, "message": "There is no plan in this chat yet."}
    try:
        card = votes.cast_vote(plan_id, user_id, option_id)
    except votes.VoteError as exc:
        return {"voted": False, "reason": exc.kind, "message": exc.message}
    name = next((o["name"] for o in card["options"] if o["option_id"] == card["my_vote"]), None)
    return {"voted": True, "voted_for": name, **card}


# ── 9c2. Why a place doesn't work ─────────────────────────────────────────────
@tool
def note_why_not(option_id: str, reason: str, about_speaker: bool, config: RunnableConfig = None) -> dict:
    """The SPEAKER says why one of the plan's options doesn't work for them ("Avec is too far for me", "no parking
    there"): remember the reason, so SeatAll learns what they tend to turn down. `option_id` from the plan block;
    `reason` is their reason as a short plain phrase in their own terms ("too far", "no parking", "too loud for a
    birthday"), never a category you pick. `about_speaker`: true when the reason is the speaker's own ("too far for
    me"), false when they say it about someone else ("Anu would find it too far"): only a person's own reason is kept.
    Not for dietary or health needs (remember_preference keeps those privately). It changes nothing in the plan: carry
    on (offer another option or search again).
    """
    from app.memory import turn_downs
    if not about_speaker:
        # A5 scenario: "Anu would find it too far" was saved as the speaker's own reason
        return {"done": False, "saved": False, "message": "Nothing saved: only a person's own reason is kept. Don't say "
                "you noted it; carry on with the plan (they can say it themselves)."}
    user_id, chat_id = current_ids(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"done": False, "message": "There is no plan in this chat yet."}
    return turn_downs.record(plan_id, option_id, user_id, reason)


# ── 9d. Recommend a place ─────────────────────────────────────────────────────
@tool
def recommend_place(option_id: str, config: RunnableConfig = None) -> dict:
    """Mark one of the plan's options as the SPEAKER's recommendation ("I want to recommend Bar La Rue to Anu",
    "let's keep Gemini, I love it"). `option_id` from the plan block. It stays on top when options are ranked
    again and the group sees "Beste recommends: …". It is not a vote: votes are still each person's own.
    """
    user_id, chat_id = current_ids(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"done": False, "message": "There is no plan in this chat yet."}
    return plan_store.recommend_option(plan_id, user_id, option_id)


# ── 10. Change the plan ───────────────────────────────────────────────────────
def _plan_id_or_none(config, chat_id: str):
    """The plan this run is about (the server-resolved one, else the chat's default), or None."""
    return plan_store.current_plan_id(chat_id, current_plan_ref(config))


def _nth(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _day(config, date: Optional[str], time_of_day: Optional[str] = None) -> tuple[Optional[str], Optional[dict]]:
    """A tool's `date` as YYYY-MM-DD, worked out in code from the person's words ("next Friday", "tomorrow", "the
    24th") or passed through, on the person's own calendar. Returns (date, None), or (None, a reply to give the model)
    when the day is ambiguous or unclear. An ambiguous "next Friday" in the person's OWN message is asked about once
    even if the model already picked a date (it used to pick Oct 23 in one run and Oct 30 in another)."""
    from app.services import clock
    from app.services.time_text import resolve_day
    if not date:
        return None, None
    user_tz, _ = current_timezones(config)
    today = clock.today_in(user_tz)                                    # the request clock, as the prompt's "Today"
    now = clock.now_in(user_tz).strftime("%H:%M")                     # a weekday whose time has passed is next week's
    kind, day, options = resolve_day(f"{date} {time_of_day or ''}", today, now)
    said_kind, _, said_options = resolve_day(run_state(config).get("user_message") or "", today, now)
    if said_kind == "ambiguous" and (kind == "ambiguous" or day in said_options):
        options = said_options
    elif kind == "date":
        return day.isoformat(), None
    if options:
        first, second = options
        return None, {"done": False, "ambiguous_day": [first.isoformat(), second.isoformat()],
                      "message": f"That day could be {first:%a %b} {first.day} or {second:%a %b} {second.day}. Ask the "
                                 f"person which, once, in a few words (\"this {first:%A} the {_nth(first.day)}, or the "
                                 f"{_nth(second.day)}?\"), then call again with the day they choose."}
    return None, {"done": False, "message": f"I can't tell which day \"{date}\" is: pass the person's words "
                                            "(\"Friday\", \"tomorrow\", \"the 24th\") or YYYY-MM-DD."}


def _when(date: str | None, time_of_day: str | None, venue_tz: str, plan_id: str | None = None) -> str:
    """'2026-10-18' + '1pm' (or a named time like 'lunch' or 'afternoon') as an ISO datetime at the venue's clock.

    With no date, the plan's own day is used: "can we do lunch instead?" means the same day."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.db.models import Plan
    from app.persistence.messages import _uuid
    from app.services.time_text import to_clock
    clock_time = to_clock(time_of_day)
    if not date and plan_id:
        with session_scope() as s:
            plan = s.get(Plan, _uuid(plan_id))
            if plan is not None and plan.start_at is not None:
                date = plan.start_at.astimezone(ZoneInfo(plan.timezone or venue_tz)).date().isoformat()
    if not date or not clock_time:
        raise PlanActionError("invalid", "I need the day and the time")
    return datetime.fromisoformat(f"{date}T{clock_time}").replace(tzinfo=ZoneInfo(venue_tz)).isoformat()


def _guarded(fn):
    try:
        return {"done": True, **(fn() or {})}
    except PlanActionError as exc:
        return {"done": False, "message": exc.message}


@tool
def suggest_change(kind: str, date: Optional[str] = None, time_of_day: Optional[str] = None,
                   option_id: Optional[str] = None, note: Optional[str] = None, config: RunnableConfig = None) -> dict:
    """Record that the speaker would like something changed, WITHOUT declining. Use it for
    "I can't make it, can we do Sunday morning?" or "can we go somewhere else?".
      - kind "time": give `time_of_day` exactly as the person said it ("lunch", "afternoon", "11am", "7:30pm"; the
        server turns a named time into a clock time) and `date` (the day as the person said it ("Friday", "next Friday", "tomorrow", "the 24th") or YYYY-MM-DD) only if they named a different day;
        without a date it is the plan's own day. Never ask the person for an exact clock time when they gave a
        named one: record the suggestion and let the organizer decide.
      - kind "venue": give the `option_id` of one of this plan's options.
      - kind "other": give a `note`.
    The organizer decides; nothing changes until they accept.
    """
    date, asked = _day(config, date, time_of_day)
    if asked:
        return asked
    user_id, chat_id = current_ids(config)
    _, venue_tz = current_timezones(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"done": False, "message": "There is no plan in this chat yet."}
    return _guarded(lambda: plan_suggestions.create(
        plan_id, user_id, kind, _when(date, time_of_day, venue_tz, plan_id) if kind == "time" else None, option_id, note))


@tool
def set_plan_budget(tier: Optional[int] = None, change: Optional[str] = None, config: RunnableConfig = None) -> dict:
    """Set how much this outing should cost, for the whole plan: 1 = $ (cheap), 2 = $$, 3 = $$$, 4 = $$$$.
    Call it whenever someone asks about price for this outing: "somewhere cheaper", "nothing fancy", "under $20",
    "let's splurge". Pass `change` "cheaper" or "pricier" for a step from the current budget (the server works it
    out: the plan's budget, else the group's), or `tier` for a level they named. Anyone in the plan can set it. It is
    saved on the plan (not anyone's profile), so it stays when people join or leave, and it wins over everyone's
    profile budgets. Then rank again with this budget_tier.
    """
    # One budget tool (batch 4c): the step was the model's arithmetic over two sources (the plan block's line or
    # resolve_participants' tier), and update_plan_details / remember_preference could set it too.
    user_id, chat_id = current_ids(config)
    plan_id = plan_store.open_plan_id(chat_id, user_id, current_plan_ref(config), lambda pid: bind_plan(config, pid))
    if not plan_id:
        return {"done": False, "message": "I couldn't save that for this plan."}
    step = {"cheaper": -1, "pricier": 1}.get((change or "").strip().lower())
    if step is not None:
        now = _current_budget(chat_id, user_id, plan_id)
        tier = max(1, min(4, now + step))
        if tier == now:
            return {"done": False, "budget_tier": now,
                    "message": f"The budget is already {'$' * now}, as {'low' if step < 0 else 'high'} as it goes."}
    if tier is None:
        return {"done": False, "message": "Pass a tier (1–4) or change \"cheaper\" / \"pricier\"."}
    return _guarded(lambda: plan_edits.set_budget(plan_id, user_id, tier))


def _current_budget(chat_id: str, user_id: str, plan_id: str) -> int:
    """The budget a "cheaper" steps from: the plan's own, else the group's combined one ($$ when nobody said)."""
    from app.db.models import Plan, PlanParticipant
    from app.persistence.messages import _uuid
    with session_scope() as s:
        plan = s.get(Plan, _uuid(plan_id))
        if plan is not None and plan.budget_tier:
            return plan.budget_tier
        ids = [str(u) for u in s.scalars(select(PlanParticipant.user_id).where(
            PlanParticipant.plan_id == _uuid(plan_id), PlanParticipant.user_id.is_not(None),
            PlanParticipant.response_status != "declined"))] or [user_id]
    profile = resolution.build_plan_profile(user_id, ids)
    return (profile.get("budget") or {}).get("tier") or 2


@tool
def update_plan_details(title: Optional[str] = None, party_size: Optional[int] = None,
                        occasion: Optional[str] = None, config: RunnableConfig = None) -> dict:
    """Change the plan's title, party size or occasion (ORGANIZER ONLY; anyone may set an occasion the plan doesn't
    have yet). It changes them at once: nobody else's agreement depends on these. For the area, search with area= (it
    saves it); for the time use set_plan_time; for the budget, set_plan_budget.
    """
    user_id, chat_id = current_ids(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"done": False, "message": "There is no plan in this chat yet."}
    changes = {k: v for k, v in {"title": title, "party_size": party_size, "occasion": occasion}.items() if v is not None}
    if set(changes) == {"occasion"} and plan_edits.occasion_if_empty(plan_id, occasion):
        # a plan with no occasion yet just gets it (nothing agreed is changed): no confirmation, carry on planning
        return {"done": True, "changed": ["occasion"], "message": f"Saved the occasion ({occasion}). Carry on with the plan."}
    # No "yes" round trip: nothing anyone else agreed to changes (decided 2026-10-24: a yes only where money or other
    # people's agreement is at stake). The model-set `confirmed` flag it used to rely on is gone.
    refused = _not_organizer(plan_id, user_id)
    if refused:
        return refused
    return _guarded(lambda: plan_edits.update_details(plan_id, user_id, changes))


@tool
def switch_plan(plan_id: str, config: RunnableConfig = None) -> dict:
    """Work on a different plan of this chat for the rest of this turn. The prompt lists the chat's
    other plans ("Other plans in this chat") with their ids; use one of those when the person is
    clearly talking about it (for example cancelling an earlier booking while a new plan is
    open). Only plans of this chat that the speaker is part of can be chosen. The next message
    starts on the chat's default plan again, so switch again if it is still about the other one.
    """
    from app.db.models import PlanParticipant
    from app.persistence.messages import _uuid
    user_id, chat_id = current_ids(config)
    with session_scope() as s:
        plan = plan_store.current_plan(s, chat_id, plan_id)            # this chat's, and still going
        me = _uuid(user_id)
        member = plan is not None and me is not None and s.scalar(
            select(PlanParticipant.id).where(PlanParticipant.plan_id == plan.id, PlanParticipant.user_id == me)) is not None
        if not member:
            return {"switched": False, "message": "That isn't one of this chat's plans that you are part of."}
        out = {"id": str(plan.id), "title": plan.title, "status": plan.status,
               "when": plan_edits.when_text(plan.start_at, plan.timezone) if plan.start_at else None}   # local, not UTC
    bind_plan(config, out["id"])
    return {"switched": True, "plan": out, "message": "Now working on that plan."}


@tool
def start_new_plan(title: Optional[str] = None, config: RunnableConfig = None) -> dict:
    """Start a SEPARATE plan in this chat for a different outing, leaving the plan in the plan block exactly as it is
    (its places, votes, time and people stay). Only when the person says it's another outing, not a change to this
    one (a change is update_plan_details, set_plan_time or a new search on this plan); when that isn't clear, ask
    first. The rest of this turn works on the new plan (the speaker organizes it): carry on as with any new plan,
    resolve_participants first. `title`: a short name if they gave one ("Sunday brunch").
    """
    import uuid
    from app.db.models import Plan
    user_id, chat_id = current_ids(config)
    run = run_state(config)
    if run.get("pinned"):
        return {"started": False, "message": "This chat belongs to one plan. A separate outing is planned from the "
                                             "group chat or the private SeatAll chat."}
    if run.get("new_plan_id"):                      # one new plan per turn, however often it is called
        bind_plan(config, run["new_plan_id"])
        return {"started": True, "plan": {"id": run["new_plan_id"]}, "message": "Already started in this turn: "
                "you are on the new plan. Carry on with it."}
    old = _plan_id_or_none(config, chat_id)
    if old is None:
        return {"started": False, "message": "This chat has no open plan yet: just plan this one (resolve_participants)."}
    with session_scope() as s:
        plan = plan_store.start_separate_plan(s, chat_id, user_id, title)
        if plan is None:
            return {"started": False, "message": "Only someone on SeatAll can start a plan."}
        new, old_title = str(plan.id), s.get(Plan, uuid.UUID(old)).title
    bind_plan(config, new)
    run["new_plan_id"] = new
    from app.agents import decisions, routing
    moved, guide = routing.move_to_new_plan(run.get("routing_note"), old, new, chat_id, user_id)
    if moved:
        run["routing"] = guide                      # this turn's routing, for the new plan
    elif run.get("routing"):
        run["routing"] = {k: v for k, v in run["routing"].items() if k != "occasion"}   # never the old plan's occasion
    decisions.log_decision("new_plan", plan_id=new, conversation_id=chat_id, user_id=user_id,
                           input_summary=run.get("user_message") or "", output={"previous_plan": old})
    return {"started": True, "plan": {"id": new, "title": (title or "").strip() or None},
            "previous_plan": {"id": old, "title": old_title},
            "message": "Started a separate plan; the other one is unchanged (it is under \"Other plans in this chat\"). "
                       "Carry on with this one: who's coming first."}


@tool
def decide_suggestion(accept: bool, suggestion_id: Optional[str] = None, config: RunnableConfig = None) -> dict:
    """Accept or dismiss a change someone suggested (ORGANIZER ONLY). With no `suggestion_id` it acts on the one open
    suggestion; with several open it returns them (`several_open`) so the organizer can say which. Accepting a new
    time moves the plan and asks everyone to confirm again, so it first returns a summary (needs_confirmation) and
    happens on the organizer's own yes in their next message; dismissing, or accepting a place, happens at once.
    """
    user_id, chat_id = current_ids(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"done": False, "message": "There is no plan in this chat yet."}
    refused = _not_organizer(plan_id, user_id)
    if refused:
        return refused
    try:
        open_ones = [x for x in plan_suggestions.list_for(plan_id, user_id) if x["status"] == "open"]
    except PlanActionError as exc:
        return {"done": False, "message": exc.message}
    chosen = [x for x in open_ones if suggestion_id in (None, x["id"])]
    if not chosen:
        return {"done": False, "status": "none_open", "message": "There is no open suggestion."}
    if len(chosen) > 1:
        return {"done": False, "status": "several_open", "open": chosen}
    stored = _stored(config, plan_id, user_id, "reschedule")
    if stored and stored.get("suggestion"):
        return _accept_time_suggestion(config, plan_id, user_id, stored)
    pick = chosen[0]
    if accept and pick["kind"] == "time":
        # moving the plan resets everyone's answer: the organizer's own yes, checked by the server (it used to be a
        # model-set `confirmed` flag), through the same gate as moving the time
        # the organizer's own day and time, when they gave one while accepting ("ok, Sunday at 6:30pm" for a
        # suggested Sunday): the summary used to show the suggestion's 7 PM and the 6:30 was lost
        start = _organizer_time(config, plan_id, pick["proposed_start_at"]) or pick["proposed_start_at"]
        params = {"start": start, "suggestion": pick["id"]}
        when = plan_edits.when_text(datetime.fromisoformat(start), _plan_tz(plan_id))
        blocked = _propose_or_go(config, plan_id, user_id, "reschedule", params,
                                 f"Move the plan to {when} ({pick['by'] or 'someone'}'s suggestion). Everyone is "
                                 "asked to confirm again.")
        if blocked is not None:
            return {"done": False, **blocked}
        return _moved(plan_id, lambda: _guarded(lambda: plan_suggestions.resolve(plan_id, pick["id"], user_id, True,
                                                                                 start_at=start)))
    return _guarded(lambda: plan_suggestions.resolve(plan_id, pick["id"], user_id, accept))


def _organizer_time(config, plan_id: str, suggested_iso: str) -> str | None:
    """The day and time the person gave in this message, as an ISO time at the venue, or None if they gave no time.
    With no day named, the suggestion's day ("ok, but at 6:30")."""
    from app.services import clock
    from app.services.time_text import resolve_day, to_clock
    run = run_state(config)
    message = run.get("user_message") or ""
    if not said_a_time(run) or not to_clock(message):
        return None
    user_tz, venue_tz = current_timezones(config)
    kind, day, _ = resolve_day(message, clock.today_in(user_tz), clock.now_in(user_tz).strftime("%H:%M"))
    date = day.isoformat() if kind == "date" else datetime.fromisoformat(suggested_iso).astimezone(
        clock.zone(venue_tz)).date().isoformat()
    try:
        return plan_edits.parse_when(_when(date, to_clock(message), venue_tz, plan_id), venue_tz).isoformat()
    except PlanActionError:
        return None


def _accept_time_suggestion(config, plan_id: str, user_id: str, stored: dict) -> dict:
    """The organizer's yes to accepting someone's suggested time, whichever tool the model called next."""
    if _propose_or_go(config, plan_id, user_id, "reschedule", stored, "") is not None:
        return {"done": False, "message": "That suggestion is no longer waiting for a yes."}
    return _moved(plan_id, lambda: _guarded(lambda: plan_suggestions.resolve(
        plan_id, stored["suggestion"], user_id, True, start_at=stored.get("start"))))


def _start(plan_id: str):
    from app.db.models import Plan
    from app.persistence.messages import _uuid
    with session_scope() as s:
        plan = s.get(Plan, _uuid(plan_id))
        return plan.start_at if plan is not None else None


def _moved(plan_id: str, change) -> dict:
    """Run a change to the plan's time; when the time did move, say which of the plan's places still have a table
    then (`tables_at_new_time`), so nobody finds out at Book."""
    before = _start(plan_id)
    out = change()
    if isinstance(out, dict) and _start(plan_id) != before:
        rechecked = booking_flow.recheck_options(plan_id)
        if rechecked:
            out = {**out, "tables_at_new_time": rechecked}
    return out


def _plan_tz(plan_id: str) -> str:
    from app.db.models import Plan
    from app.persistence.messages import _uuid
    with session_scope() as s:
        plan = s.get(Plan, _uuid(plan_id))
        return (plan.timezone if plan is not None else None) or "America/Chicago"


def _stored(config, plan_id: str, user_id: str, kind: str) -> dict | None:
    """The proposal this person just said yes to (confirmations.confirmed_proposal): carry out exactly that, whatever
    details the model passed this time. None when this message isn't a clear yes to one."""
    return confirmations.confirmed_proposal(plan_id, user_id, kind, run_state(config))


def _propose_or_go(config, plan_id: str, user_id: str, kind: str, params: dict, summary: str):
    """The confirmation gate (persistence/confirmations.py): None means this exact action was just confirmed
    by the person's own message in this run; otherwise a result that carries the proposal to show them."""
    return confirmations.gate(plan_id, user_id, kind, params, summary, run_state(config))


def _not_organizer(plan_id: str, user_id: str) -> dict | None:
    """Refuse before proposing anything: there is no point asking a non-organizer to confirm."""
    from app.db.models import Plan
    from app.persistence.messages import _uuid
    with session_scope() as s:
        plan = s.get(Plan, _uuid(plan_id))
        if plan is None or plan.organizer_id != _uuid(user_id):
            return {"done": False, "message": "Only the plan's organizer can do that."}
    return None


@tool
def set_plan_time(time_of_day: Optional[str] = None, date: Optional[str] = None, config: RunnableConfig = None) -> dict:
    """The plan's day and time, from the person's own words ("dinner Friday at 8", "can we move it to Sunday at
    6:30?", "how about lunch instead?"). The server works out what it means from who is speaking and whether the plan
    has a time, so this is the one tool for a time:
      - the organizer, and the plan has no time yet: saved at once (nothing was agreed before).
      - the organizer, and the plan has a time: moving it asks everyone to confirm again, so the first call returns a
        summary (needs_confirmation); on their own yes in their next message, calling again carries out exactly what
        was proposed. A new time on the day someone suggested accepts that suggestion. A booked plan can't be moved:
        the booking has to be cancelled first.
      - anyone else: it becomes a suggestion (`suggested`); the organizer decides.
    `date` is the day as the person said it ("Friday", "next Friday", "tomorrow", "the 24th") or YYYY-MM-DD, on the
    user's calendar (leave it out to keep the plan's own day); `time_of_day` a clock time ("20:00", "8pm") or a named
    time ("dinner", "lunch"), at the venue (leave it out when they named only a day: the plan's own time is kept). If the chat has no plan yet, this starts one (in a group chat, with the
    group), so the time is never lost.
    When the plan already has places, `tables_at_new_time` says whether each restaurant or bar has a table at the new
    time (no_table_at_time with `alternatives`, no_tables_that_day), with the summary too, before the go-ahead: the
    organizer and the group need to know before agreeing or voting.
    """
    # One tool instead of set_plan_time / reschedule_plan / suggest_change for a time (batch 4b): the model chose
    # among them by facts the code knows (who is the organizer, whether the plan has a time), and got it wrong some
    # of the time (test_001: the organizer moved the time with reschedule_plan instead of accepting the suggestion).
    user_id, chat_id = current_ids(config)
    _, venue_tz = current_timezones(config)
    plan_id = _plan_id_or_none(config, chat_id)
    organizer = bool(plan_id) and _not_organizer(plan_id, user_id) is None
    if organizer:
        stored = _stored(config, plan_id, user_id, "reschedule")          # their yes to a move proposed before
        if stored and stored.get("suggestion"):
            return _accept_time_suggestion(config, plan_id, user_id, stored)
        if stored and _propose_or_go(config, plan_id, user_id, "reschedule", stored, "") is None:
            return _moved(plan_id, lambda: _guarded(lambda: plan_edits.reschedule(plan_id, user_id, stored["start"])))
    date, asked = _day(config, date, time_of_day)
    if asked:
        return asked
    if plan_id and time_of_day is None and date:
        time_of_day = _plan_clock(plan_id)             # "can we do Sunday instead?": the plan's own time, on Sunday
    if time_of_day is None:
        return {"done": False, "message": "No time was given: check calendars (check_availability) or ask what time "
                                          "suits them."}
    if plan_id and not said_a_time_here(config):
        # a time comes only from the person's own words; a day alone ("can we do Sunday instead?") keeps the plan's time
        kept = _plan_clock(plan_id) if date and _said_a_day(config) else None
        if not kept:
            return {"done": False, "message": "They didn't say a time in this message: don't pick one. Check calendars "
                                              "(check_availability) or ask what time suits them."}
        time_of_day = kept
    if plan_id and not organizer:
        try:
            when = _when(date, time_of_day, venue_tz, plan_id)
        except PlanActionError as exc:
            return {"done": False, "message": exc.message}
        out = _guarded(lambda: plan_suggestions.create(plan_id, user_id, "time", when, None, None))
        return {**out, "suggested": True, "note": "Only the organizer changes the time: this is a suggestion for them."} \
            if out.get("done", True) else out
    if plan_id and _start(plan_id) is not None:
        return _move_time(config, plan_id, user_id, date, time_of_day, venue_tz)
    if not said_a_time_here(config):
        return {"done": False, "message": "They didn't say a time in this message: don't pick one. Check calendars "
                                          "(check_availability) or ask what time suits them."}
    if not plan_id:
        # "brunch Sunday 11am" with no plan yet: the time starts the plan (as a budget does), instead of a dead end
        # that left the model asking who's coming while the time was dropped. The sender is its organizer.
        plan_id = plan_store.open_plan_id(chat_id, user_id, None, lambda pid: bind_plan(config, pid))
        if not plan_id:
            return {"done": False, "message": "There is no plan in this chat yet."}
    try:
        when = _when(date, time_of_day, venue_tz, plan_id)
    except PlanActionError as exc:
        return {"done": False, "message": exc.message}
    return _moved(plan_id, lambda: _guarded(lambda: plan_edits.set_first_time(plan_id, user_id, when)))


def _said_a_day(config) -> bool:
    """Whether the person's own message names a day ("Sunday", "the 30th", "tomorrow")."""
    from app.services import clock
    from app.services.time_text import resolve_day
    user_tz, _ = current_timezones(config)
    return resolve_day(run_state(config).get("user_message") or "", clock.today_in(user_tz))[0] in ("date", "ambiguous")


def _plan_clock(plan_id: str) -> str | None:
    """The plan's own local clock time ("19:00"), or None when it has no time."""
    start = _start(plan_id)
    return start.astimezone(ZoneInfo(_plan_tz(plan_id))).strftime("%H:%M") if start else None


def _move_time(config, plan_id: str, user_id: str, date, time_of_day, venue_tz: str) -> dict:
    """The organizer moves a plan that has a time: a summary first, through the gate. On the day of someone's open
    time suggestion, it accepts that suggestion (with the organizer's own time) instead of leaving it open."""
    from app.services import clock
    try:
        when = _when(date, time_of_day, venue_tz, plan_id)
    except PlanActionError as exc:
        return {"done": False, "message": exc.message}
    moment = plan_edits.parse_when(when, venue_tz)
    tz = clock.zone(_plan_tz(plan_id))
    try:
        same_day = [x for x in plan_suggestions.list_for(plan_id, user_id) if x["status"] == "open" and
                    x["kind"] == "time" and x.get("proposed_start_at") and
                    datetime.fromisoformat(x["proposed_start_at"]).astimezone(tz).date() == moment.astimezone(tz).date()]
    except PlanActionError:
        same_day = []
    text = plan_edits.when_text(moment, venue_tz)
    if len(same_day) == 1:
        pick = same_day[0]
        params = {"start": moment.isoformat(), "suggestion": pick["id"]}
        summary = f"Move the plan to {text} ({pick['by'] or 'someone'}'s suggestion). Everyone is asked to confirm again."
    else:
        params, summary = {"start": moment.isoformat()}, f"Move the plan to {text}. Everyone else will be asked to confirm again."
    blocked = _propose_or_go(config, plan_id, user_id, "reschedule", params, summary)
    if blocked:
        # the places at the new time come with the summary, before the go-ahead, not after the move
        tables = booking_flow.recheck_options(plan_id, at=moment)
        return {"done": False, **blocked, **({"tables_at_new_time": tables} if tables else {})}
    if params.get("suggestion"):
        return _moved(plan_id, lambda: _guarded(lambda: plan_suggestions.resolve(plan_id, params["suggestion"], user_id,
                                                                                 True, start_at=params["start"])))
    return _moved(plan_id, lambda: _guarded(lambda: plan_edits.reschedule(plan_id, user_id, when)))


@tool
def hand_off_plan(to_name: str, config: RunnableConfig = None) -> dict:
    """Give the plan to another person who has accepted it (ORGANIZER ONLY): they become the
    organizer and the only one who can book. `to_name` is their first name.

    Nothing changes on the first call: it returns a summary (needs_confirmation). On the organizer's own go-ahead in
    their next message, calling it again carries out exactly what was proposed.
    """
    user_id, chat_id = current_ids(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"done": False, "message": "There is no plan in this chat yet."}
    refused = _not_organizer(plan_id, user_id)
    if refused:
        return refused
    stored = _stored(config, plan_id, user_id, "hand_off")
    if stored and _propose_or_go(config, plan_id, user_id, "hand_off", stored, "") is None:
        return _guarded(lambda: plan_edits.hand_off(plan_id, user_id, stored["to"]))
    from app.persistence.plans import current_plan
    try:
        with session_scope() as s:
            part = prefs_memory._find_participant(s, current_plan(s, chat_id, current_plan_ref(config)), to_name)
            target = str(part.user_id) if part and part.user_id else None
            target_name = s.get(User, part.user_id).display_name if target else None
    except prefs_memory.PreferenceError as exc:
        return {"done": False, "message": str(exc)}
    if not target:
        return {"done": False, "message": f"{to_name} isn't in this plan."}
    blocked = _propose_or_go(config, plan_id, user_id, "hand_off", {"to": target},
                             f"Hand the plan to {target_name}. They become the organizer and the only one who can book; you won't be able to.")
    if blocked:
        return {"done": False, **blocked}
    return _guarded(lambda: plan_edits.hand_off(plan_id, user_id, target))


@tool
def cancel_plan(config: RunnableConfig = None) -> dict:
    """Cancel the whole plan and tell everyone (ORGANIZER ONLY). If the plan has a booking, that booking is cancelled
    too, and the summary says the venue and any fee.

    Nothing changes on the first call: it returns a summary (needs_confirmation). On the organizer's own go-ahead in
    their next message, calling it again carries out exactly what was proposed. To cancel just a booking and keep
    the plan, use cancel_booking instead.
    """
    user_id, chat_id = current_ids(config)
    plan_id = _plan_id_or_none(config, chat_id)
    if not plan_id:
        return {"done": False, "message": "There is no plan in this chat yet."}
    refused = _not_organizer(plan_id, user_id)
    if refused:
        return refused
    # Whether there is a booking, and what cancelling it costs, is known here (the model used to pass with_booking,
    # and the organizer confirmed "This also cancels its booking" without seeing the fee). The fee is part of what is
    # confirmed: if it changes before the yes, the summary is shown again.
    preview = booking_flow.cancel_booking(plan_id, user_id, False)
    live = bool(preview.get("needs_confirmation"))
    fee = preview.get("fee_cents", 0) if live else 0
    summary = "Cancel the whole plan and tell everyone."
    if live:
        summary += (f" This also cancels the booking at {preview['venue_name']}: "
                    + (f"it costs ${fee / 100:.0f} now." if fee else "that is free."))
    blocked = _propose_or_go(config, plan_id, user_id, "cancel_plan", {"with_booking": live, "fee_cents": fee}, summary)
    if blocked:
        return {"done": False, **blocked}
    return _guarded(lambda: plan_edits.cancel_plan(plan_id, user_id, live))


# ── 11. Cancel the booking (GUARDED) ──────────────────────────────────────────
@tool
def cancel_booking(config: RunnableConfig = None) -> dict:
    """Cancel this plan's booking (only the plan's organizer can); the plan stays, back to planning with its options
    and votes, so the group can pick again.

    Nothing is cancelled on the first call: it returns the venue's cancellation policy and the fee that applies right
    now, as a summary (needs_confirmation). On the organizer's own go-ahead in their next message, calling it
    again cancels it (the fee is checked again then). It is cancelled only when the result says cancelled=true.
    """
    user_id, chat_id = current_ids(config)
    plan_id = _plan_id_or_none(config, chat_id)
    preview = booking_flow.cancel_booking(plan_id, user_id, False)      # who may, what it costs: no side effects
    if not preview.get("needs_confirmation"):
        return preview                                                 # not the organizer, nothing to cancel, provider down…
    fee = preview["fee_cents"]
    summary = f"Cancel the booking at {preview['venue_name']}. " + (f"It costs ${fee / 100:.0f} now." if fee else "It is free.")
    blocked = _propose_or_go(config, plan_id, user_id, "cancel_booking", {"fee_cents": fee}, summary)
    if blocked:
        return {**{k: v for k, v in preview.items() if k != "message"}, **blocked}
    return booking_flow.cancel_booking(plan_id, user_id, True)


@tool
def search_events(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    free_only: bool = False,
    category: Optional[list] = None,
    keywords: Optional[str] = None,
    area: Optional[str] = None,
    mood: Optional[str] = None,
    config: RunnableConfig = None,
) -> dict:
    """What's on in Chicago: concerts, comedy, festivals, free events, get-togethers, food events and more, read from the
    stored events list (nothing is booked or checked live). Returns up to 6 events, each with when, venue, price, a link and
    who listed it.

    `date_from` / `date_to` are ISO dates (YYYY-MM-DD) worked out from what the person said ("this Saturday",
    "next weekend"); leave both out for the next two weeks. Nothing before tomorrow is offered. `free_only=True` for
    "free" ones; `category` is a list of music, comedy_theatre, food_drink, festival_celebration, arts_culture, sports,
    social (get-togethers: trivia, meetups, run clubs); `keywords` for names and subjects ("jazz", "pizza");
    `area` for a neighborhood or venue ("Wicker Park"). `mood` is how the person wants it to feel ("cozy date night",
    "high-energy with friends", "something chill"): use it whenever they describe a feel instead of a kind of event.

    Events marked `confirmed: false` come from a single post: tell the person it is unconfirmed and to check the link.
    Events are suggestions with a link: they are not saved on the plan, cannot be voted on yet, and cannot be booked here.
    """
    from datetime import date
    from app.services import events_search
    try:
        first = date.fromisoformat(date_from) if date_from else None
        last = date.fromisoformat(date_to) if date_to else None
    except ValueError:
        return {"status": "bad_dates", "count": 0, "events": [], "message": "Dates must be YYYY-MM-DD."}
    try:
        found = events_search.search(start=first, end=last, free_only=bool(free_only), categories=list(category or []),
                                     keywords=keywords or "", area=area or "", mood=mood or "", limit=12)
    except events_search.EventsUnavailable as exc:
        return {"status": "events_unavailable", "count": 0, "events": [], "message": f"{exc} No events were made up."}
    if not found["events"]:
        return {"status": "no_events", **found, "message": "Nothing matched. Suggest widening the dates or dropping a filter."}
    # keywords only rank: an event asked for by name ("let's go to Acoustic Open Mic") may not be there at all, and the
    # nearest other one came back as if it were (agent edge cases, 2026-11-04)
    named = bool((keywords or "").strip()) and not any(events_search.mentions(e, keywords) for e in found["events"])
    events = _with_group_fit(config, found["events"])[:6]
    user_id, chat_id = current_ids(config)
    saved = plan_store.record_event_options(chat_id, user_id, events[:5], current_plan_ref(config), lambda pid: bind_plan(config, pid))
    events = [{**e, **({"option_id": saved[e["id"]]} if e["id"] in saved else {})} for e in events]
    note = ("`group_match_score` is how well the group's availability fits (counts only: `fits`); events are listed best fit first. "
            "Say how many are free, never who. No score means nobody's calendar or times are known.")
    out = {"status": "ok", **{**found, "events": events, "count": len(events)}, "match_note": note}
    if named:
        out["keywords_matched"] = False
        out["message"] = (f"Nothing on the events list matches \"{keywords.strip()}\". Say that first, plainly; these are "
                          "other things on, not it. Never present one of them as what was asked for.")
    return out


def _with_group_fit(config, events: list[dict]) -> list[dict]:
    """Add the group's availability fit to each event (the plan's people, else the group in this chat, else the speaker) and
    order best fit first; an event nobody can be checked for keeps its search order, after the scored ones. Counts only."""
    from datetime import datetime
    from app.services.resolution import active_member_ids, group_for_chat
    user_id, chat_id = current_ids(config)
    _, venue_tz = current_timezones(config)
    group = group_for_chat(chat_id)
    # the plan's own people when there is a plan (who is in it, declined ones left out); before that, the group in this chat
    # and the speaker, or just the speaker in a private chat
    members = [] if _plan_id_or_none(config, chat_id) else list(dict.fromkeys([user_id, *(active_member_ids(group) if group else [])]))
    try:
        fits = availability_store.event_fits(
            chat_id, members, venue_tz,
            [{"start_at": datetime.fromisoformat(e["start_at"]), "end_at": datetime.fromisoformat(e["end_at"]) if e["end_at"] else None,
              "all_day": e.get("all_day")} for e in events], plan_id=current_plan_ref(config))
    except Exception:
        log.exception("could not check the group's availability for the events")
        return events
    out = []
    for e, fit in zip(events, fits):
        if fit["score"] is None:
            out.append({**e, "fits": "availability unknown"})
            continue
        text = f"{fit['free']} of {fit['of']} free" if fit["of"] else ""
        if fit["of_usual"]:
            text = (text + ", " if text else "") + f"{fit['fits_usual_times']} of {fit['of_usual']} fit their usual times"
        out.append({**e, "group_match_score": fit["score"], "fits": text})
    scored = sorted((e for e in out if "group_match_score" in e), key=lambda e: -e["group_match_score"])
    return scored + [e for e in out if "group_match_score" not in e]


def _event_of_option(config, chat_id: str, option_id: str) -> str | None:
    """The stored event's id behind one of this plan's event options (A2: a later message picks the event by the
    option_id the plan block shows, since the search's event ids are gone from the trimmed transcript)."""
    from sqlalchemy import select
    from app.db.models import PlanOption
    from app.persistence.messages import _uuid
    plan_id, oid = _uuid(_plan_id_or_none(config, chat_id) or ""), _uuid(option_id)
    if plan_id is None or oid is None:
        return None
    with session_scope() as s:
        return s.scalar(select(PlanOption.external_id).where(PlanOption.id == oid, PlanOption.plan_id == plan_id,
                                                             PlanOption.source == "events"))


@tool
def choose_event(event_id: str, config: RunnableConfig = None) -> dict:
    """The group (or the person) wants to go to one of the events search_events returned: save it on the plan as an
    option, so people can vote and say they're in. Pass the event's `id` from the search result, or its `option_id`
    when it is already one of the plan's options (the plan block lists them), exactly.

    If the plan has no time yet and the speaker is its organizer, the plan's time becomes the event's start (the event
    sets the time; a day-long event with no listed time sets none); anyone else's pick sends the event's start to the
    organizer as a time suggestion. If the plan already has a different time, nothing is
    moved: say so, and the organizer decides with set_plan_time. Events are not booked here: the people get tickets or
    sign up on the event's link (`tickets`), so never offer to book one.
    """
    from datetime import datetime, timezone
    from app.services import events_search
    user_id, chat_id = current_ids(config)
    found = events_search.get_event(event_id) or events_search.get_event(_event_of_option(config, chat_id, event_id) or "")
    if found is None:
        return {"done": False, "message": "That event isn't in the list any more (or the id is wrong): search again and pass an id from the results."}
    event = events_search.present(found)
    saved = plan_store.record_event_option(chat_id, user_id, event, current_plan_ref(config), lambda pid: bind_plan(config, pid))
    if saved is None:
        return {"done": False, "message": "There is no plan to put the event on yet."}
    plan_id = saved["plan_id"]
    out = {"done": True, "option_id": saved["option_id"], "event": event["title"], "when": event["when"], "venue": event["venue"],
           "tickets": event["link"], "confirmed": event["confirmed"]}
    start = found["start_at"]
    organizer = _not_organizer(plan_id, user_id) is None
    if found["all_day"] or start <= datetime.now(timezone.utc):
        out["time_note"] = "The event lists no start time, so no time was set: ask the organizer what time suits them."
    elif _start(plan_id) is None and organizer:
        try:
            out["time_set"] = _guarded(lambda: plan_edits.set_first_time(plan_id, user_id, start.isoformat()))
        except Exception:
            out["time_note"] = "The plan's time could not be set from the event: ask the organizer."
    elif _start(plan_id) is None:
        # a guest's pick: the event's start goes to the organizer as a time suggestion (A2: the reply said "I've
        # suggested it to Beste" with nothing sent), so the organizer decides with one tap
        try:
            made = _guarded(lambda: plan_suggestions.create(plan_id, user_id, "time", start.isoformat(), None, None))
        except Exception:
            made = {"done": False}
        out["time_note"] = (f"The event starts {event['when']}. Only the organizer sets the plan's time, so it was sent to them "
                            "as a suggestion: say so; they decide." if made.get("done", True) else
                            f"The event starts {event['when']}: only the organizer sets the plan's time, so mention it to them.")
    else:
        out["time_note"] = f"The event starts {event['when']}; the plan already has a time, which was not changed."
    out["next_step"] = ("Tell them it is saved with vote buttons and where to get tickets; ask who else is coming if the plan has no "
                        "people yet. Never offer to book it.")
    return out


ALL_TOOLS = [
    resolve_participants,
    check_availability,
    offer_availability,
    search_places,
    search_events,
    choose_event,
    rank_venues,
    scout_venues,
    check_weather,
    check_table_availability,
    book_reservation,
    cancel_booking,
    remember_preference,
    recall_memory,
    set_my_rsvp,
    get_plan_status,
    cast_my_vote,
    note_why_not,
    remind_to_vote,
    recommend_place,
    suggest_change,
    decide_suggestion,
    set_plan_budget,
    update_plan_details,
    set_plan_time,
    switch_plan,
    start_new_plan,
    hand_off_plan,
    cancel_plan,
]

def _for_model(tool):
    """Every tool's result passes through privacy.for_model (batch 2): private profile data never reaches the model,
    whichever tool returns it. functools.wraps keeps the signature, which LangChain reads to inject `config`.
    The repeat guard (app/agents/repeat_guard.py) stops the same call with the same answer being made over and over
    in one turn."""
    import functools
    from app.agents import repeat_guard
    from app.agents.privacy import for_model
    inner, name = tool.func, tool.name

    @functools.wraps(inner)
    def guarded(*args, **kwargs):
        call = {**kwargs, "_args": list(args)} if args else kwargs      # LangChain passes keywords; just in case
        stop = repeat_guard.before(name, call)
        if stop is not None:
            return stop
        speaker = current_ids(kwargs.get("config"))[0] if kwargs.get("config") else None
        return repeat_guard.after(name, call, for_model(inner(*args, **kwargs), speaker))
    tool.func = guarded
    return tool


ALL_TOOLS = [_for_model(t) for t in ALL_TOOLS]

# The restaurant tools (S24b2), bound according to routing's restaurant level (app/agents/routing.restaurant_level):
# "full" (the default, and routing off or shadow) binds every tool; "search" leaves out the table check and booking
# (an outing out of the house that is not food, where finding places still helps); "none" leaves out all five
# (a plan at someone's home). Everything else is always bound.
TABLE_TOOLS = ("scout_venues", "check_table_availability", "book_reservation")     # the scout checks tables too
RESTAURANT_TOOLS = ("search_places", "rank_venues") + TABLE_TOOLS


def left_out(routing: dict | None) -> tuple[str, ...]:
    """The tools not to bind for this run (none unless live routing says so)."""
    level = (routing or {}).get("restaurants", "full")
    return RESTAURANT_TOOLS if level == "none" else TABLE_TOOLS if level == "search" else ()


def tools_for(routing: dict | None) -> list:
    """The tools to bind for this run."""
    out = left_out(routing)
    return [t for t in ALL_TOOLS if t.name not in out] if out else ALL_TOOLS
