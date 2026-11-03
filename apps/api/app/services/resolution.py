# app/services/resolution.py
# Who is this plan with? Resolves group references and people mentions to IDS,
# scoped to what the speaker can actually see, and builds the plan profile with the
# agreed fallbacks for missing data.
#
#   resolve_group(user_id, text)      -> matched | ambiguous | unsure | not_found | no_group_mentioned
#   resolve_people(user_id, text)     -> matched ids, ambiguous first names, unknown names
#   build_plan_profile(...)           -> combined prefs + fallbacks + data gaps for the agent
#
# Deterministic on purpose: easy to test, and the LLM only ever chooses between the
# options this module hands back — it never invents a group or a person.

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import date

from app.data.directory import USERS, GUESTS, GROUPS, active_member_ids

# ── Text helpers ─────────────────────────────────────────────────────────────

# Words that say nothing about WHICH group.
FILLER = {
    "a", "an", "the", "my", "our", "with", "and", "of", "for", "to", "us", "s", "new", "old",
    "group", "crew", "club", "team", "gang", "squad", "bunch", "friends", "friend",
    "people", "folks", "usual", "duo", "dinner", "lunch", "brunch", "breakfast", "drinks",
}
# Words that point at "a group" without naming it.
GROUP_WORDS = {"group", "crew", "club", "team", "gang", "squad", "bunch", "people", "folks", "usual"}
DAY_WORDS = {
    "mon": {"monday", "mondays", "mon"}, "tue": {"tuesday", "tuesdays", "tue", "tues"},
    "wed": {"wednesday", "wednesdays", "wed"}, "thu": {"thursday", "thursdays", "thu", "thurs"},
    "fri": {"friday", "fridays", "fri"}, "sat": {"saturday", "saturdays", "sat"},
    "sun": {"sunday", "sundays", "sun"},
}
TIME_WORDS = set().union(*DAY_WORDS.values()) | {
    "weekend", "weekends", "tonight", "today", "tomorrow", "night", "morning", "evening", "afternoon",
}

STALE_DAYS = 180


def _norm(text: str) -> str:
    """Lowercase, drop emoji/punctuation, collapse spaces. "Wine Thursday 🍷" -> "wine thursday"."""
    out = []
    for ch in (text or "").lower():
        cat = unicodedata.category(ch)
        out.append(ch if cat[0] in ("L", "N") else " ")
    return " ".join("".join(out).split())


def _has(phrase: str, text: str) -> bool:
    return bool(phrase) and re.search(rf"\b{re.escape(phrase)}\b", text) is not None


def _words(text: str) -> set[str]:
    return set(text.split())


# ── Groups ───────────────────────────────────────────────────────────────────

def groups_for(user_id: str, include_archived: bool = False) -> list[dict]:
    """Groups where the user is an ACTIVE member (the only ones they may reference)."""
    out = []
    for g in GROUPS.values():
        if g["status"] == "archived" and not include_archived:
            continue
        if any(m["user_id"] == user_id and m["status"] == "active" for m in g["members"]):
            out.append(g)
    return out


def group_for_chat(chat_id: str) -> dict | None:
    """The group whose shared chat this is, if any."""
    return next((g for g in GROUPS.values() if g.get("chat_id") == chat_id), None)


def _score_group(g: dict, msg: str) -> tuple[int, str]:
    words = _words(msg)
    name = _norm(g["name"])
    if _has(name, msg):
        return 100, "name"
    for alias in g.get("aliases", []):
        if _has(_norm(alias), msg):
            return 90, "alias"

    name_words = [w for w in name.split() if w not in FILLER]
    if len(name_words) >= 2 and all(w in words for w in name_words):
        return 80, "name_words"

    mentions_group = bool(words & GROUP_WORDS)
    rec = g.get("recurring") or {}
    if rec and mentions_group and words & DAY_WORDS.get(rec.get("day"), set()):
        return 60, "recurring_day"

    # Weak: a distinctive (non-time) word from the name/aliases + a group-ish word.
    distinctive = {w for w in name_words if w not in TIME_WORDS}
    for alias in g.get("aliases", []):
        distinctive |= {w for w in _norm(alias).split() if w not in FILLER | TIME_WORDS}
    if mentions_group and words & distinctive:
        return 50, "weak_word"
    return 0, ""


def _group_card(g: dict) -> dict:
    """What the agent may show the user about a group."""
    return {
        "group_id": g["group_id"], "name": g["name"], "type": g["type"],
        "member_count": len(active_member_ids(g, include_guests=True)),
        "recurring": g.get("recurring"), "archived": g["status"] == "archived",
    }


def resolve_group(user_id: str, text: str) -> dict:
    """Find which of the user's groups a message refers to.

    status:
      matched            one clear group               -> group, (archived flag)
      ambiguous          two+ similar groups           -> options; ask "which one?"
      unsure             one weak candidate            -> options; ask "do you mean X?"
      not_found          group-ish words, no match     -> your_groups; ask / offer to create
      no_group_mentioned nothing group-like in the text
    """
    msg = _norm(text)
    scored = []
    for g in groups_for(user_id, include_archived=True):
        score, why = _score_group(g, msg)
        if g["status"] == "archived" and score < 100:
            continue  # past groups only on their exact name
        if score:
            scored.append((score, why, g))
    scored.sort(key=lambda x: -x[0])

    if scored:
        top = scored[0][0]
        contenders = [s for s in scored if s[0] >= max(50, top - 19)]
        if top >= 60 and len(contenders) == 1:
            g = contenders[0][2]
            return {"status": "matched", "group": g, "match": contenders[0][1],
                    "archived": g["status"] == "archived"}
        options = sorted((_group_card(s[2]) for s in contenders), key=lambda c: c["group_id"])
        if len(contenders) >= 2:
            return {"status": "ambiguous", "options": options,
                    "question": "Which group do you mean: " + " or ".join(o["name"] for o in options) + "?"}
        return {"status": "unsure", "options": options,
                "question": f"Do you mean {options[0]['name']}?"}

    if _words(msg) & (GROUP_WORDS | {"friends"}):
        mine = [_group_card(g) for g in groups_for(user_id)]
        return {"status": "not_found", "your_groups": mine,
                "question": "Which group do you mean? Or tell me who's coming and I can plan for them."}
    return {"status": "no_group_mentioned"}


# ── People ───────────────────────────────────────────────────────────────────

def _person(pid: str) -> dict | None:
    return USERS.get(pid) or GUESTS.get(pid)


def _full_name(p: dict) -> str:
    return f"{p['name']} {p['last_name']}" if p.get("last_name") else p["name"]


def visible_people(user_id: str) -> list[dict]:
    """Everyone the user can refer to: their friends + guests they invited or share a group with."""
    me = USERS.get(user_id) or {}
    ids = set(me.get("friend_ids", []))
    for gid, g in GUESTS.items():
        if g.get("invited_by") == user_id:
            ids.add(gid)
    for grp in GROUPS.values():
        member_ids = {m["user_id"] for m in grp["members"] if m["status"] != "left"}
        if user_id in member_ids:
            ids |= {m for m in member_ids if m in GUESTS}
    return [p for p in (_person(i) for i in sorted(ids)) if p]


def resolve_people(user_id: str, text: str, names: list[str] | None = None) -> dict:
    """Resolve people mentioned in `text` to ids.

    Order: @handle -> full name -> first name. A first name shared by two visible
    people is AMBIGUOUS (never guessed). `names` = the individual names the model
    heard; any that don't resolve come back as `unknown` (not on SeatAll, or not
    someone this user knows — we never reach outside their circle).
    """
    # The names the model heard are searched too: a call with only `names` (no text) must still find them,
    # never silently drop them (that left "add Anu" with nobody added and nothing to say why).
    searched = " ".join([text or ""] + [n for n in (names or []) if n])
    raw = searched.lower()
    msg = _norm(searched)
    people = visible_people(user_id)
    me = USERS.get(user_id) or {}

    matched: list[str] = []
    resolved_first: set[str] = set()

    handles = set(re.findall(r"@([a-z0-9_]+)", raw))
    for p in people:
        if p.get("handle") and p["handle"] in handles:
            matched.append(p["user_id"])
            resolved_first.add(_norm(p["name"]))

    for p in people:
        if p["user_id"] not in matched and p.get("last_name") and _has(_norm(_full_name(p)), msg):
            matched.append(p["user_id"])
            resolved_first.add(_norm(p["name"]))

    by_first: dict[str, list[dict]] = {}
    for p in people:
        by_first.setdefault(_norm(p["name"]), []).append(p)

    ambiguous = {}
    for first, cands in by_first.items():
        if first in resolved_first or first == "guest" or not _has(first, msg):
            continue
        if len(cands) == 1:
            matched.append(cands[0]["user_id"])
        else:
            ambiguous[first] = [
                {"user_id": c["user_id"], "label": f"{_full_name(c)}" + (f" (@{c['handle']})" if c.get("handle") else "")}
                for c in cands
            ]

    known_names = {_norm(p["name"]) for p in people} | {_norm(_full_name(p)) for p in people}
    self_names = {_norm(me.get("name", "")), _norm(_full_name(me)) if me else ""}
    candidates = list(names or [])
    unknown, seen = [], set()
    for n in candidates:
        key = _norm(n)
        if not key or key in seen or key in self_names or key in known_names:
            continue
        seen.add(key)
        unknown.append(n.strip())

    return {"matched": sorted(set(matched)), "ambiguous": ambiguous, "unknown": unknown}


# ── Plan profile with fallbacks + data gaps ──────────────────────────────────

def _display_names(people: list[dict]) -> dict[str, str]:
    """First name, or "Sam R." when two people in the plan share a first name."""
    counts = Counter(_norm(p["name"]) for p in people)
    out = {}
    for p in people:
        if counts[_norm(p["name"])] > 1 and p.get("last_name"):
            out[p["user_id"]] = f"{p['name']} {p['last_name'][0]}."
        else:
            out[p["user_id"]] = p["name"]
    return out


def _median_tier(tiers: list[int]) -> int:
    s = sorted(tiers)
    mid = len(s) // 2
    if len(s) % 2:
        return s[mid]
    return int((s[mid - 1] + s[mid]) / 2 + 0.5)  # round half up: $ and $$ -> $$


def _is_stale(updated_at: str | None, today: date | None = None) -> bool:
    if not updated_at:
        return False
    try:
        return ((today or date.today()) - date.fromisoformat(updated_at)).days > STALE_DAYS
    except ValueError:
        return False


def _with_overrides(person: dict, override: dict | None) -> dict:
    """The person as they are for THIS plan: one-off or friend-stated preferences layered on
    their profile (lists add up, a budget replaces). Their stored profile is untouched."""
    if not override:
        return person
    prefs = dict(person.get("preferences") or {})
    for key, value in override.items():
        prefs[key] = value if key == "budget_tier" else sorted(set(prefs.get(key) or []) | set(value))
    return {**person, "preferences": prefs}


def rank_activities(lists: list[list[str] | None]) -> list[dict]:
    """What people love doing (onboarding's activity_interests, A1), most people first: [{key, name, people}].
    Each person counts once per activity; ids not on the outing sheet are skipped. Counts only, never who."""
    from app.registry import outings
    counts = Counter(k for one in lists for k in dict.fromkeys(one or []))
    return [{"key": k, "name": o.name, "people": n} for k, n in counts.most_common() if (o := outings.lookup(k))]


def build_plan_profile(organizer_id: str, member_ids: list[str], guest_ids: list[str] | None = None,
                       extra_guests: list[dict] | None = None, group: dict | None = None,
                       food: bool = True, pending_ids: list[str] | None = None,
                       overrides: dict[str, dict] | None = None, plan_budget: int | None = None) -> dict:
    """Combine everyone's preferences for ONE outing, applying the agreed fallbacks.

    member_ids: SeatAll users in the plan. guest_ids: GUESTS records in the plan.
    extra_guests: new-shape dicts for people described only in chat (no id yet).
    plan_budget: the budget set on the plan itself (said in chat, or picked in the plan editor). It wins over
    everyone's profiles, so changing who is coming never silently undoes it.
    """
    people = [_with_overrides(USERS[m], (overrides or {}).get(m)) for m in member_ids if m in USERS]
    people += [GUESTS[g] for g in (guest_ids or []) if g in GUESTS]
    people += list(extra_guests or [])
    names = _display_names(people)
    norms = (group or {}).get("norms") or {}

    def pref(p, f):
        return (p.get("preferences") or {}).get(f)

    def declined(p):
        return set((p.get("meta") or {}).get("declined") or [])

    def source(p, f):
        return ((p.get("meta") or {}).get("source") or {}).get(f)

    # Dietary: union of what's known. Unknown is NOT "none".
    dietary = sorted({d for p in people for d in (pref(p, "dietary") or [])})

    likes = Counter(c for p in people for c in (pref(p, "cuisines_like") or []))
    dislikes = sorted({c for p in people for c in (pref(p, "cuisines_dislike") or [])})
    vibes = Counter(v for p in people for v in (pref(p, "vibe") or []))
    for v in norms.get("vibe", []):
        vibes[v] += 1

    # Budget: the plan's own -> members' median -> group norm -> $$.
    tiers = [pref(p, "budget_tier") for p in people if pref(p, "budget_tier")]
    if plan_budget:
        budget = {"tier": plan_budget, "source": "plan", "min": min(tiers, default=None), "max": max(tiers, default=None)}
    elif tiers:
        budget = {"tier": _median_tier(tiers), "source": "members", "min": min(tiers), "max": max(tiers)}
    elif norms.get("budget_tier"):
        budget = {"tier": norms["budget_tier"], "source": "group_norm", "min": None, "max": None}
    else:
        budget = {"tier": 2, "source": "default", "min": None, "max": None}
    budget["conflict"] = bool(tiers) and max(tiers) - min(tiers) >= 2

    # Where: group norm -> organizer's area -> the Loop.
    organizer = USERS.get(organizer_id) or {}
    if norms.get("home_area"):
        where = {"area": norms["home_area"], "source": "group_norm"}
    elif pref(organizer, "home_area"):
        where = {"area": pref(organizer, "home_area"), "source": "organizer"}
    else:
        where = {"area": "the Loop", "source": "default"}
    travel = [
        {"name": names[p["user_id"]], "home_area": pref(p, "home_area"),
         "max_travel_minutes": pref(p, "max_travel_minutes"), "transport": pref(p, "transport")}
        for p in people if pref(p, "home_area")
    ]

    # Data gaps — tells the agent what to ask, what never to ask, what to confirm.
    ask_dietary, do_not_ask, confirm, with_cal, pref_times, no_time = [], [], [], [], [], []
    for p in people:
        pid, dname, dec = p["user_id"], names[p["user_id"]], declined(p)
        if food and pref(p, "dietary") is None and "dietary" not in dec:
            ask_dietary.append({"user_id": pid, "name": dname})
        if dec:
            do_not_ask.append({"user_id": pid, "name": dname, "fields": sorted(dec)})
        inferred = sorted(f for f, s in ((p.get("meta") or {}).get("source") or {}).items() if s == "inferred")
        if inferred:
            confirm.append({"user_id": pid, "name": dname, "fields": inferred,
                            "stale": _is_stale((p.get("meta") or {}).get("updated_at"))})
        if p.get("member_type") == "guest":
            continue  # guests have no calendar; organizer speaks for them
        if (p.get("mock_calendar") or {}).get("connected"):
            with_cal.append(dname)
        elif pref(p, "preferred_times"):
            pref_times.append({"user_id": pid, "name": dname, "times": pref(p, "preferred_times")})
        else:
            no_time.append({"user_id": pid, "name": dname})

    conflicts = []
    if budget["conflict"]:
        conflicts.append({"type": "budget", "description":
                          f"Budgets range from {'$' * budget['min']} to {'$' * budget['max']}."})
    clash = sorted(set(likes) & set(dislikes))
    if clash:
        conflicts.append({"type": "cuisine", "description":
                          f"Someone likes and someone dislikes: {', '.join(clash)}."})
    if food and likes and not any(n >= 2 for n in likes.values()) and len(people) > 1:
        conflicts.append({"type": "cuisine", "description": "No cuisine is shared by two or more people."})

    pending = [{"user_id": u, "name": (USERS.get(u) or GUESTS.get(u) or {}).get("name", u)}
               for u in (pending_ids or [])]

    return {
        "members": [{"user_id": p["user_id"], "name": names[p["user_id"]],
                     "kind": "guest" if p.get("member_type") == "guest" else "member"} for p in people],
        "member_count": len(people),
        "pending_members": pending,
        "dietary_must_accommodate": dietary,
        "cuisines_ranked": [c for c, _ in likes.most_common()],
        "cuisines_shared": [c for c, n in likes.most_common() if n >= 2],
        "cuisines_avoid": dislikes,
        "vibes_ranked": [v for v, _ in vibes.most_common()],
        "activities_loved": rank_activities([pref(p, "activity_interests") for p in people]),
        "budget": budget,
        "location": where,
        "travel": travel,
        "group_norms": norms,
        "group_norms_inferred": ((group or {}).get("meta") or {}).get("source", {}).get("norms") == "inferred",
        "conflicts": conflicts,
        "data_gaps": {
            "ask_dietary_once": ask_dietary,
            "do_not_ask": do_not_ask,
            "confirm_inferred": confirm,
        },
        "scheduling": {
            "calendar_connected": with_cal,
            "use_preferred_times": pref_times,
            "no_time_info": no_time,
        },
    }
