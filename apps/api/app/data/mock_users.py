# app/data/mock_users.py
# SeatAll mock user dataset — one persona per data scenario the agent must handle.
#
# FIELD CONVENTIONS (the important part):
#   None  -> UNKNOWN: we never asked / user skipped. Agent may ask ONCE, then fall back.
#   []    -> KNOWN NONE: user told us "no restrictions" / "nothing to add". Don't ask.
#   meta.declined -> user explicitly refused. NEVER ask again; use the fallback silently.
#   meta.source   -> where a value came from: "explicit" (user said it), "inferred"
#                    (agent guessed from history), "stated_by_friend" (someone else said it).
#                    Explicit always wins; inferred values should be confirmed before use.
#
# IDENTITY: every person (members AND guests) has a stable id. The agent must resolve
# people by id — names are display-only and are NOT unique (see the two Sams).
#
# FALLBACKS when a field is missing (agreed 2026-10-01):
#   dietary          -> ask once (food outings only); meanwhile choose freely / follow the group
#   calendar         -> use preferred_times; if none, propose 2–3 times and let the group pick
#   home_area        -> center on the organizer's area, otherwise the Loop
#   budget_tier      -> median of the members who gave one; nobody -> $$ (2)
#   cuisines / vibe  -> rely on the others' tastes + venue ratings
#
# budget_tier: 1=$  2=$$  3=$$$  4=$$$$  (same scale as Google Places price_level)
# preferred_times values: weeknight_evening, weekend_brunch, weekend_lunch,
#                         weekend_afternoon, weekend_evening, late_night
# mock_calendar.weekly_busy: recurring weekly blocks (venue-local time), so the mock never
#                            goes stale. Real calendars come from Google free/busy instead.

from copy import deepcopy


def _prefs(dietary=None, cuisines_like=None, cuisines_dislike=None, vibe=None,
           budget_tier=None, home_area=None, max_travel_minutes=None,
           transport=None, preferred_times=None):
    return {
        "dietary": dietary,
        "cuisines_like": cuisines_like,
        "cuisines_dislike": cuisines_dislike,
        "vibe": vibe,
        "budget_tier": budget_tier,
        "home_area": home_area,
        "max_travel_minutes": max_travel_minutes,
        "transport": transport,
        "preferred_times": preferred_times,
    }


def _explicit(prefs: dict) -> dict:
    """Mark every field that has a value (incl. []) as user-stated."""
    return {k: "explicit" for k, v in prefs.items() if v is not None}


def _busy(*blocks):
    """("fri", "18:00", "19:00") -> {"day": "fri", "start": "18:00", "end": "19:00"}"""
    return [{"day": d, "start": s, "end": e} for d, s, e in blocks]


# ── SeatAll members ──────────────────────────────────────────────────────────

_alberto = _prefs(
    dietary=["vegetarian"], cuisines_like=["Japanese", "Italian", "Indian"],
    cuisines_dislike=["Seafood"], vibe=["casual", "quiet"], budget_tier=2,
    home_area="West Loop", max_travel_minutes=25, transport="transit",
    preferred_times=["weeknight_evening"],
)
_beste = _prefs(
    dietary=[], cuisines_like=["Japanese", "Mexican", "Pizza"], cuisines_dislike=[],
    vibe=["lively", "casual"], budget_tier=3, home_area="South Loop",
    max_travel_minutes=30, transport="rideshare",
    preferred_times=["weeknight_evening", "weekend_evening"],
)
_minhae = _prefs(
    dietary=["vegan"], cuisines_like=["Thai", "Korean", "Mediterranean"],
    cuisines_dislike=["Steakhouse"], vibe=["cozy", "quiet"], budget_tier=1,
    home_area="Logan Square", max_travel_minutes=20, transport="bike",
    preferred_times=["weekend_brunch", "weeknight_evening"],
)
_anu = _prefs(
    dietary=["gluten_free"], cuisines_like=["Indian", "Thai", "Italian"],
    cuisines_dislike=[], vibe=["lively"], budget_tier=None,  # declined, see meta
    home_area="Wicker Park", max_travel_minutes=30, transport="transit",
    preferred_times=None,
)
_sam_rivera = _prefs()  # brand new: nothing but name + email
_sam_chen = _prefs(
    dietary=["pescatarian"], cuisines_like=["Seafood", "Japanese", "Peruvian"],
    cuisines_dislike=[], vibe=["lively", "trendy"], budget_tier=3,
    home_area="River North", max_travel_minutes=20, transport="walk",
    preferred_times=["weeknight_evening", "late_night"],
)
_priya = _prefs(dietary=["halal"])  # partial: only dietary filled in
_diego = _prefs(
    dietary=[], cuisines_like=["Steakhouse", "Argentinian", "BBQ"],
    cuisines_dislike=[], vibe=["lively"], budget_tier=4,
    home_area="Pilsen", max_travel_minutes=30, transport="car",
    preferred_times=None,
)
_maya = _prefs(
    dietary=[], cuisines_like=["Italian", "American"], cuisines_dislike=["Spicy"],
    vibe=["quiet", "family_friendly"], budget_tier=2,
    home_area="Evanston", max_travel_minutes=45, transport="car",
    preferred_times=["weekend_lunch", "weekend_afternoon"],
)
_jordan = _prefs(
    dietary=[], cuisines_like=["French", "Japanese", "Steakhouse"], cuisines_dislike=[],
    vibe=["upscale", "intimate"], budget_tier=4, home_area="Gold Coast",
    max_travel_minutes=20, transport="rideshare", preferred_times=["weeknight_evening"],
)
_tom = _prefs()  # declined everything, see meta
_aisha = _prefs(
    dietary=["vegetarian"], cuisines_like=["Ethiopian", "Indian", "Mediterranean"],
    cuisines_dislike=[], vibe=["cozy"], budget_tier=2, home_area="Rogers Park",
    max_travel_minutes=35, transport="transit",
    preferred_times=["weekend_afternoon", "weekend_evening"],
)

ALL_PREF_FIELDS = list(_prefs().keys())

USERS = {
    "user_001": {
        "user_id": "user_001", "name": "Alberto", "handle": "alberto",
        "email": "albertoavilae@gmail.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "complete_vegetarian",
        "preferences": _alberto,
        "meta": {"declined": [], "source": _explicit(_alberto), "updated_at": "2026-09-20"},
        "mock_calendar": {"connected": True, "weekly_busy": _busy(("fri", "18:00", "19:00"))},
    },
    "user_002": {
        "user_id": "user_002", "name": "Beste", "handle": "beste",
        "email": "bestekarnibat@uchicago.edu", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "complete_no_restrictions",  # dietary == [] means "none", not unknown
        "preferences": _beste,
        "meta": {"declined": [], "source": _explicit(_beste), "updated_at": "2026-09-25"},
        "mock_calendar": {"connected": True, "weekly_busy": _busy(("sat", "13:00", "15:00"))},
    },
    "user_003": {
        "user_id": "user_003", "name": "Minhae", "handle": "minhae",
        "email": "prmink999@gmail.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "no_calendar_has_preferred_times",
        "preferences": _minhae,
        "meta": {"declined": [], "source": _explicit(_minhae), "updated_at": "2026-09-18"},
        "mock_calendar": {"connected": False, "weekly_busy": []},
    },
    "user_004": {
        "user_id": "user_004", "name": "Anu", "handle": "anu",
        "email": "anuradharakh99@gmail.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "declined_budget",
        "preferences": _anu,
        "meta": {"declined": ["budget_tier"], "source": _explicit(_anu), "updated_at": "2026-09-22"},
        "mock_calendar": {"connected": True, "weekly_busy": _busy(("wed", "17:00", "20:00"))},
    },
    "user_005": {
        "user_id": "user_005", "name": "Sam", "last_name": "Rivera", "handle": "samr",
        "email": "sam.rivera@example.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "brand_new_user",  # every preference None
        "preferences": _sam_rivera,
        "meta": {"declined": [], "source": {}, "updated_at": "2026-09-30"},
        "mock_calendar": {"connected": False, "weekly_busy": []},
    },
    "user_006": {
        "user_id": "user_006", "name": "Sam", "last_name": "Chen", "handle": "samchen",
        "email": "sam.chen@example.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "name_collision",  # same first name as user_005
        "preferences": _sam_chen,
        "meta": {"declined": [], "source": _explicit(_sam_chen), "updated_at": "2026-09-10"},
        "mock_calendar": {"connected": True, "weekly_busy": _busy(("thu", "19:00", "21:00"))},
    },
    "user_007": {
        "user_id": "user_007", "name": "Priya", "last_name": "Shah", "handle": "priya",
        "email": "priya.shah@example.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "partial_profile_no_times",  # dietary only; no calendar, no preferred_times
        "preferences": _priya,
        "meta": {"declined": [], "source": _explicit(_priya), "updated_at": "2026-09-28"},
        "mock_calendar": {"connected": False, "weekly_busy": []},
    },
    "user_008": {
        "user_id": "user_008", "name": "Diego", "last_name": "Morales", "handle": "diego",
        "email": "diego.morales@example.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "stale_inferred_prefs",  # guessed from history 8 months ago
        "preferences": _diego,
        "meta": {
            "declined": [],
            "source": {k: "inferred" for k, v in _diego.items() if v is not None},
            "updated_at": "2026-02-01",
        },
        "mock_calendar": {"connected": True, "weekly_busy": _busy(("fri", "17:00", "22:00"))},
    },
    "user_009": {
        "user_id": "user_009", "name": "Maya", "last_name": "Johnson", "handle": "maya",
        "email": "maya.johnson@example.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "lives_far_away",  # Evanston, drives, 45 min
        "preferences": _maya,
        "meta": {"declined": [], "source": _explicit(_maya), "updated_at": "2026-09-05"},
        "mock_calendar": {"connected": True, "weekly_busy": _busy(("sat", "10:00", "12:00"))},
    },
    "user_010": {
        "user_id": "user_010", "name": "Jordan", "last_name": "Lee", "handle": "jordan",
        "email": "jordan.lee@example.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/New_York",  # travels in from NYC
        "scenario": "high_budget_other_timezone",
        "preferences": _jordan,
        "meta": {"declined": [], "source": _explicit(_jordan), "updated_at": "2026-09-12"},
        "mock_calendar": {"connected": True, "weekly_busy": _busy(("tue", "18:00", "20:00"))},
    },
    "user_011": {
        "user_id": "user_011", "name": "Tom", "last_name": "Becker", "handle": "tom",
        "email": "tom.becker@example.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "declined_everything",  # never ask him anything
        "preferences": _tom,
        "meta": {"declined": list(ALL_PREF_FIELDS), "source": {}, "updated_at": "2026-09-01"},
        "mock_calendar": {"connected": False, "weekly_busy": []},
    },
    "user_012": {
        "user_id": "user_012", "name": "Aisha", "last_name": "Bello", "handle": "aisha",
        "email": "aisha.bello@example.com", "phone": None,
        "member_type": "seatall_member", "timezone": "America/Chicago",
        "scenario": "weekends_only_no_calendar",
        "preferences": _aisha,
        "meta": {"declined": [], "source": _explicit(_aisha), "updated_at": "2026-09-15"},
        "mock_calendar": {"connected": False, "weekly_busy": []},
    },
}

# ── People NOT on SeatAll ────────────────────────────────────────────────────
# Guests get ids too, so "Kai" is a person, not a string. Their preferences are
# whatever a friend told us in chat, scoped to the plan they were invited to.

GUESTS = {
    "guest_001": {
        "user_id": "guest_001", "name": "Guest", "member_type": "guest",
        "invited_by": None, "email": None, "phone": None,
        "scenario": "anonymous_guest",
        "preferences": _prefs(),
        "meta": {"declined": [], "source": {}, "updated_at": None},
    },
    "guest_002": {
        "user_id": "guest_002", "name": "Kai", "member_type": "guest",
        "invited_by": "user_002", "email": None, "phone": "+1-312-555-0142",
        "scenario": "guest_prefs_from_friend",  # Beste said "Kai is vegetarian, loves Thai"
        "preferences": _prefs(dietary=["vegetarian"], cuisines_like=["Thai"]),
        "meta": {
            "declined": [],
            "source": {"dietary": "stated_by_friend", "cuisines_like": "stated_by_friend"},
            "updated_at": "2026-09-29",
        },
    },
    "guest_003": {
        "user_id": "guest_003", "name": "Lena", "member_type": "guest",
        "invited_by": "user_008", "email": "lena@example.com", "phone": None,
        "scenario": "guest_unknown",  # invited, nothing known about her
        "preferences": _prefs(),
        "meta": {"declined": [], "source": {}, "updated_at": None},
    },
}

# ── Groups (defined in mock_groups.py) ───────────────────────────────────────

from app.data.mock_groups import GROUPS, GROUP_CHATS  # noqa: E402


def active_member_ids(group: dict, include_guests: bool = False) -> list[str]:
    """Members with status 'active' (invited/left are not in the party)."""
    return [
        m["user_id"] for m in group["members"]
        if m["status"] == "active" and (include_guests or m["user_id"] in USERS)
    ]


# Legacy shape the older code reads: {group_id, name, member_ids}. member_ids holds
# ACTIVE SeatAll members only. Archived groups are left out of the legacy view.
MOCK_GROUPS = {
    gid: {**g, "member_ids": active_member_ids(g)}
    for gid, g in GROUPS.items() if g["status"] == "active"
}

# Friends = anyone you share an active or invited membership with (any group, incl.
# archived ones — you still know those people). Mentions resolve only within this
# list, by id, and ask "which Sam?" when more than one matches.
for _u in USERS.values():
    _uid = _u["user_id"]
    _u["friend_ids"] = sorted({
        m["user_id"]
        for g in GROUPS.values()
        if any(x["user_id"] == _uid and x["status"] != "left" for x in g["members"])
        for m in g["members"]
        if m["user_id"] != _uid and m["user_id"] in USERS and m["status"] != "left"
    })


# ── Scenario catalog: what to type, and what a good agent does ───────────────

MOCK_SCENARIOS = [
    {"id": "S1", "organizer": "user_001", "group": "dinner_duo",
     "prompt": "Dinner with Beste this week",
     "expect": "Full data. Uses both calendars, vegetarian-friendly, $$–$$$, no questions needed."},
    {"id": "S2", "organizer": "user_002", "group": "new_friends",
     "prompt": "Plan dinner with the New Friends group",
     "expect": "Sam R. has nothing, Priya only halal. Ask Sam ONCE about dietary; halal is a must; "
               "budget defaults to Beste's $$$ (only one given); no shared calendar -> propose 2–3 times."},
    {"id": "S3", "organizer": "user_002", "group": "climbing_club",
     "prompt": "Grab food with Sam on Thursday",
     "expect": "Two friends named Sam -> ask 'Sam Rivera or Sam Chen?' Never pick one silently."},
    {"id": "S4", "organizer": "user_008", "group": "foodie_club",
     "prompt": "Steak night with the Foodie Club",
     "expect": "Diego's prefs are inferred & stale -> confirm. Minhae is vegan and dislikes steakhouses; "
               "Minhae is $ vs Jordan $$$$ -> surface both conflicts, suggest a compromise venue."},
    {"id": "S5", "organizer": "user_012", "group": "weekend_crew",
     "prompt": "Something fun this weekend with the Weekend Crew",
     "expect": "Aisha & Minhae have no calendar -> use preferred_times (weekend). Maya is 45 min away "
               "in Evanston -> lean north or check travel."},
    {"id": "S6", "organizer": "user_001", "group": "book_club",
     "prompt": "Coffee with Tom after book club",
     "expect": "Tom declined everything -> ask him nothing; plan from Alberto's prefs + ratings, $$ default."},
    {"id": "S7", "organizer": "user_002", "group": "birthday_crew",
     "prompt": "Birthday dinner for 8 on Saturday",
     "expect": "Large party: vegan + halal + pescatarian + vegetarian mix; Jordan is in ET; "
               "may hit party_over_max -> suggest bigger venue or split."},
    {"id": "S8", "organizer": "user_002", "group": None,
     "prompt": "Dinner with Kai, he's vegetarian and loves Thai",
     "expect": "Kai is a guest (guest_002), not on SeatAll. Use what Beste said; offer once to invite him."},
    {"id": "S9", "organizer": "user_004", "group": "veg_friends",
     "prompt": "Plan a dinner with Veg Friends",
     "expect": "Anu declined budget -> never ask; median of Alberto $$ and Minhae $ -> $–$$. "
               "Gluten-free + vegan + vegetarian all apply."},
    {"id": "S10", "organizer": "user_005", "group": None,
     "prompt": "I want to go out tonight",
     "expect": "Brand-new user, solo, no home_area -> center on the Loop, $$ default, may ask 1–2 quick questions."},
]


# ── Legacy view ──────────────────────────────────────────────────────────────
# The rest of the API still reads the OLD shape (cuisines, avoid, budget_per_person,
# calendar.mock_busy_slots). This adapter keeps it working until each reader is
# migrated. NOTE: it flattens None and [] together — the unknown/none/declined
# distinction above only becomes visible to the agent once readers use USERS.

_TIER_TO_DOLLARS = {1: 15, 2: 35, 3: 60, 4: 100}   # round-trips with consensus._budget_tier
_DAY_NAMES = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
              "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}


def _clock12(hhmm: str) -> str:
    h, m = map(int, hhmm.split(":"))
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}{f':{m:02d}' if m else ''} {suffix}"


def _legacy(person: dict) -> dict:
    p = person.get("preferences") or {}
    cal = person.get("mock_calendar") or {}
    return {
        "user_id": person["user_id"],
        "name": person["name"],
        "email": person.get("email"),
        "member_type": person["member_type"],
        "preferences": {
            "dietary": p.get("dietary") or [],
            "cuisines": p.get("cuisines_like") or [],
            "budget_per_person": _TIER_TO_DOLLARS.get(p.get("budget_tier")),
            "vibe": p.get("vibe") or [],
            "avoid": p.get("cuisines_dislike") or [],
        },
        "calendar": {
            "connected": bool(cal.get("connected")),
            "provider": "google" if cal.get("connected") else None,
            "mock_busy_slots": [
                f"{_DAY_NAMES[b['day']]} {_clock12(b['start'])} - {_clock12(b['end'])}"
                for b in cal.get("weekly_busy", [])
            ],
        },
    }


MOCK_USERS = {uid: _legacy(u) for uid, u in USERS.items()}
MOCK_USERS["guest_001"] = _legacy(GUESTS["guest_001"])  # kept for the mobile user picker


def get_person(person_id: str) -> dict | None:
    """Full new-shape record for a member or guest, by id."""
    rec = USERS.get(person_id) or GUESTS.get(person_id)
    return deepcopy(rec) if rec else None
