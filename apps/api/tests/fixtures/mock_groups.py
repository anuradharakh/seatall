# tests/fixtures/mock_groups.py
# SeatAll mock groups — one group per resolution / planning scenario.
#
# GROUP FIELDS
#   group_id   stable id. The agent refers to groups by id once resolved, never by name.
#   name       display name. NOT unique across users (two different "Book Club"s exist).
#   aliases    other names members use ("wine night"). The agent may add one after asking.
#   type       friends   -> ongoing, no schedule
#              recurring -> meets on a schedule (see `recurring`)
#              one_off   -> created for a single outing (see `event_date`)
#   status     active | archived (archived = past/closed; only matched on its exact name)
#   members    [{user_id, role, status, joined_at}]
#                role:   owner | admin | member   (who may rename/add people/confirm bookings)
#                status: active  -> in the group
#                        invited -> asked but hasn't joined; NOT counted in the party
#                        left    -> left the group; ignored
#              user_id may be a guest id (guest_*) for one-off groups with non-SeatAll people.
#   chat_id    the group's shared chat thread. Messages there plan for this group by default.
#   recurring  {day, time, frequency} for recurring groups (venue-local time)
#   norms      what this GROUP usually does (vibe, budget_tier, home_area, split).
#              Individual member preferences are still combined fresh per outing.
#   meta       {source: explicit | inferred, updated_at}

def _m(user_id, role="member", status="active", joined_at="2026-03-01"):
    return {"user_id": user_id, "role": role, "status": status, "joined_at": joined_at}


def _group(group_id, name, owner_id, members, *, type="friends", status="active",
           aliases=None, recurring=None, norms=None, norms_source="explicit",
           event_date=None, scenario="", updated_at="2026-09-20", outing_ids=None):
    return {
        "group_id": group_id,
        "name": name,
        "aliases": aliases or [],
        "type": type,
        "status": status,
        "owner_id": owner_id,
        "members": members,
        "chat_id": f"chat_{group_id}",
        "recurring": recurring,
        "event_date": event_date,
        "norms": norms or {},
        "meta": {"source": {"norms": norms_source} if norms else {}, "updated_at": updated_at},
        "outing_ids": outing_ids or [],
        "scenario": scenario,
    }


GROUPS = {g["group_id"]: g for g in [
    # ── Ongoing friend groups ────────────────────────────────────────────────
    _group("seatall_team", "SeatAll Team", "user_002",
           [_m("user_002", "owner"), _m("user_001", "admin"), _m("user_003"), _m("user_004")],
           aliases=["the team", "capstone team", "seatall crew"],
           norms={"vibe": ["casual"], "budget_tier": 2, "home_area": "South Loop", "split": "even"},
           outing_ids=["out_001", "out_014"],
           scenario="core_team_mixed_data"),

    _group("dinner_duo", "Dinner Duo", "user_001",
           [_m("user_001", "owner"), _m("user_002")],
           scenario="generic_words_only_name"),  # must be named exactly; "dinner" alone ≠ this group

    _group("veg_friends", "Veg Friends", "user_001",
           [_m("user_001", "owner"), _m("user_003"), _m("user_004")],
           aliases=["veggie crew", "plant people"],
           scenario="no_group_norms"),

    _group("new_friends", "New Friends", "user_002",
           [_m("user_002", "owner"), _m("user_005", joined_at="2026-09-30"), _m("user_007")],
           scenario="mostly_unknown_member_data"),

    _group("foodie_club", "Foodie Club", "user_008",
           [_m("user_008", "owner"), _m("user_003"), _m("user_010")],
           norms={"vibe": ["trendy"], "budget_tier": 4}, norms_source="inferred",
           scenario="norms_conflict_with_members"),  # $$$$ steak norm vs vegan $ member

    _group("college_friends", "College Friends", "user_010",
           [_m("user_010", "owner"), _m("user_002"), _m("user_006")],
           aliases=["uni friends", "college crew"],
           norms={"home_area": "River North"},
           scenario="cross_timezone_group"),  # Jordan plans from America/New_York

    _group("old_roommates", "Old Roommates", "user_007",
           [_m("user_007", "owner"), _m("user_008", status="left")],
           scenario="everyone_else_left"),  # resolves to a solo plan

    # ── Recurring groups ─────────────────────────────────────────────────────
    _group("wine_thursday", "Wine Thursday 🍷", "user_004",
           [_m("user_004", "owner"), _m("user_002"), _m("user_009", joined_at="2026-06-12"),
            _m("user_010", status="invited", joined_at="2026-09-28")],
           type="recurring", aliases=["wine night", "thursday crew", "wine group"],
           recurring={"day": "thu", "time": "19:00", "frequency": "weekly"},
           norms={"vibe": ["cozy", "wine_bar"], "budget_tier": 3, "home_area": "West Loop",
                  "split": "even"}, norms_source="inferred",
           outing_ids=["out_101", "out_117"],
           scenario="recurring_alias_emoji_pending_member"),

    _group("thursday_climbing", "Thursday Climbing", "user_006",
           [_m("user_006", "owner"), _m("user_004"), _m("user_005")],
           type="recurring", aliases=["bouldering"],
           recurring={"day": "thu", "time": "18:00", "frequency": "weekly"},
           norms={"budget_tier": 1, "home_area": "Lakeview"},
           scenario="same_day_as_wine_thursday"),  # "my thursday group" is ambiguous for Anu

    _group("climbing_club", "Climbing Club", "user_002",
           [_m("user_002", "owner"), _m("user_005"), _m("user_006")],
           type="recurring", aliases=["climbing crew", "gym people"],
           recurring={"day": "tue", "time": "18:30", "frequency": "weekly"},
           norms={"vibe": ["casual"], "budget_tier": 1, "home_area": "Lakeview"},
           scenario="two_people_named_sam"),

    _group("weekend_crew", "Weekend Crew", "user_012",
           [_m("user_012", "owner"), _m("user_009"), _m("user_003")],
           type="recurring",
           recurring={"day": "sat", "time": "14:00", "frequency": "biweekly"},
           norms={"home_area": "Rogers Park"},
           scenario="no_shared_calendar_far_member"),

    _group("book_club", "Book Club", "user_001",
           [_m("user_001", "owner"), _m("user_011")],
           type="recurring",
           recurring={"day": "wed", "time": "19:00", "frequency": "monthly"},
           scenario="member_declined_everything"),

    _group("book_club_aisha", "Book Club", "user_012",
           [_m("user_012", "owner"), _m("user_009")],
           type="recurring",
           recurring={"day": "sun", "time": "15:00", "frequency": "monthly"},
           scenario="same_group_name_different_people"),  # only visible to its own members

    _group("lunch_bunch", "Lunch Bunch", "user_001",
           [_m("user_001", "owner"), _m("user_006"), _m("user_012")],
           type="recurring",
           recurring={"day": "fri", "time": "12:00", "frequency": "weekly"},
           scenario="generic_words_only_name"),  # "lunch with Aisha" must NOT match

    # ── One-off groups ───────────────────────────────────────────────────────
    _group("birthday_crew", "Birthday Crew", "user_002",
           [_m("user_002", "owner"), _m("user_003"), _m("user_006"), _m("user_007"),
            _m("user_008"), _m("user_009"), _m("user_010"), _m("user_012")],
           type="one_off", aliases=["beste's birthday", "birthday dinner"],
           event_date="2026-10-10",
           scenario="large_one_off_party_8"),

    _group("kai_welcome", "Kai's Welcome Dinner", "user_002",
           [_m("user_002", "owner"), _m("user_007"), _m("guest_002")],
           type="one_off", event_date="2026-10-04",
           scenario="group_includes_guest"),

    _group("maya_farewell", "Maya's Farewell", "user_002",
           [_m("user_002", "owner"), _m("user_001"), _m("user_009")],
           type="one_off", status="archived", event_date="2026-08-15",
           scenario="archived_past_event"),
]}


# ── Shared group chats (multi-sender) ────────────────────────────────────────
# In a group chat every message carries its sender. A preference someone states
# applies to THAT person, and the agent speaks about the group in aggregate.

GROUP_CHATS = {
    "chat_wine_thursday": [
        {"sender_id": "user_004", "text": "@SeatAll find us a spot for this Thursday"},
        {"sender_id": "user_009", "text": "I can only do somewhere near the Loop this week"},
        {"sender_id": "user_002", "text": "I'm skipping wine this week, somewhere with good food too pls"},
    ],
    "chat_birthday_crew": [
        {"sender_id": "user_002", "text": "@SeatAll birthday dinner for all of us on the 10th!"},
        {"sender_id": "user_003", "text": "vegan options please 🙏"},
        {"sender_id": "user_010", "text": "I land at 6pm ET that day, so later is better"},
        {"sender_id": "user_007", "text": "needs to be halal for me"},
    ],
    "chat_climbing_club": [
        {"sender_id": "user_006", "text": "@SeatAll post-climb food tuesday?"},
        {"sender_id": "user_005", "text": "I'm new here, anything works for me"},
    ],
}


# ── Group-resolution scenarios (asserted by tests/test_group_resolution.py) ──
# expect.status: matched | ambiguous | unsure | not_found | no_group_mentioned

GROUP_SCENARIOS = [
    {"id": "G1",  "user": "user_002", "text": "dinner with the SeatAll Team",
     "expect": {"status": "matched", "group_id": "seatall_team"}, "why": "exact name"},
    {"id": "G2",  "user": "user_004", "text": "dinner with my wine thursday group",
     "expect": {"status": "matched", "group_id": "wine_thursday"}, "why": "name words; emoji ignored"},
    {"id": "G3",  "user": "user_004", "text": "wine night again?",
     "expect": {"status": "matched", "group_id": "wine_thursday"}, "why": "alias"},
    {"id": "G4",  "user": "user_004", "text": "drinks with the Thursday wine people",
     "expect": {"status": "matched", "group_id": "wine_thursday"}, "why": "words in any order"},
    {"id": "G5",  "user": "user_004", "text": "dinner with my thursday group",
     "expect": {"status": "ambiguous", "options": ["thursday_climbing", "wine_thursday"]},
     "why": "Anu has two Thursday groups -> ask which"},
    {"id": "G6",  "user": "user_004", "text": "the usual thursday people",
     "expect": {"status": "ambiguous", "options": ["thursday_climbing", "wine_thursday"]},
     "why": "day + 'people' only"},
    {"id": "G7",  "user": "user_002", "text": "dinner with the wine group",
     "expect": {"status": "matched", "group_id": "wine_thursday"}, "why": "alias, from a non-owner member"},
    {"id": "G8",  "user": "user_001", "text": "dinner with the wine group",
     "expect": {"status": "not_found"}, "why": "Alberto isn't in Wine Thursday -> never matched (privacy)"},
    {"id": "G9",  "user": "user_001", "text": "coffee with Tom after book club",
     "expect": {"status": "matched", "group_id": "book_club"}, "why": "Alberto's Book Club"},
    {"id": "G10", "user": "user_009", "text": "lunch with my book club",
     "expect": {"status": "matched", "group_id": "book_club_aisha"}, "why": "same name, Maya's own group"},
    {"id": "G11", "user": "user_001", "text": "lunch with Aisha on Friday",
     "expect": {"status": "no_group_mentioned"}, "why": "generic words must not match Lunch Bunch"},
    {"id": "G12", "user": "user_001", "text": "lunch bunch this friday",
     "expect": {"status": "matched", "group_id": "lunch_bunch"}, "why": "exact generic-word name"},
    {"id": "G13", "user": "user_001", "text": "dinner this saturday",
     "expect": {"status": "no_group_mentioned"}, "why": "'dinner' alone ≠ Dinner Duo"},
    {"id": "G14", "user": "user_002", "text": "redo Maya's farewell",
     "expect": {"status": "matched", "group_id": "maya_farewell", "archived": True},
     "why": "archived group, exact name -> matched but flagged"},
    {"id": "G15", "user": "user_002", "text": "something with the farewell people",
     "expect": {"status": "not_found"}, "why": "archived groups need the exact name"},
    {"id": "G16", "user": "user_004", "text": "plan with my climbing group",
     "expect": {"status": "unsure", "options": ["thursday_climbing"]},
     "why": "weak single-word match -> confirm"},
    {"id": "G17", "user": "user_002", "text": "post-climb food with the climbing crew",
     "expect": {"status": "matched", "group_id": "climbing_club"}, "why": "alias beats weak match"},
    {"id": "G18", "user": "user_002", "text": "dinner with my friends",
     "expect": {"status": "not_found"}, "why": "group-ish words, no group -> list user's groups"},
    {"id": "G19", "user": "user_002", "text": "birthday dinner on the 10th",
     "expect": {"status": "matched", "group_id": "birthday_crew"}, "why": "alias of a one-off group"},
    {"id": "G20", "user": "user_006", "text": "college crew reunion",
     "expect": {"status": "matched", "group_id": "college_friends"}, "why": "alias, cross-timezone group"},
]

# ── Plan-building scenarios (asserted by tests/test_group_resolution.py) ─────

PLAN_SCENARIOS = [
    {"id": "P1", "user": "user_004", "group_id": "wine_thursday",
     "expect": {"members": ["user_002", "user_004", "user_009"], "pending": ["user_010"],
                "budget_tier": 3, "home_area": "West Loop", "confirm_inferred_group_norms": True},
     "why": "invited Jordan not counted; Anu declined budget so median(Beste $$$, Maya $$) -> $$$; "
            "area from group norm; inferred norms flagged for confirmation"},
    {"id": "P2", "user": "user_002", "group_id": "new_friends",
     "expect": {"ask_dietary_once": ["user_005"], "no_time_info": ["user_005", "user_007"],
                "budget_tier": 3, "budget_source": "members"},
     "why": "Sam R. unknown dietary -> ask once; Priya halal; only Beste gave a budget"},
    {"id": "P3", "user": "user_001", "group_id": "book_club",
     "expect": {"do_not_ask": ["user_011"], "ask_dietary_once": []},
     "why": "Tom declined everything -> never ask him"},
    {"id": "P4", "user": "user_008", "group_id": "foodie_club",
     "expect": {"confirm_inferred": ["user_008"], "budget_conflict": True},
     "why": "Diego's prefs inferred & stale; $ vs $$$$"},
    {"id": "P5", "user": "user_007", "group_id": "old_roommates",
     "expect": {"members": ["user_007"]}, "why": "Diego left -> solo"},
    {"id": "P6", "user": "user_002", "group_id": "kai_welcome",
     "expect": {"members": ["user_002", "user_007"], "guests": ["guest_002"]},
     "why": "guest member's stated prefs folded in"},
    {"id": "P7", "user": "user_004", "group_id": "veg_friends",
     "expect": {"do_not_ask": ["user_004"], "budget_tier": 2, "budget_source": "members",
                "dietary": ["gluten_free", "vegan", "vegetarian"]},
     "why": "Anu declined budget -> median of $$ and $ rounds to $$"},
    {"id": "P8", "user": "user_002", "group_id": "climbing_club",
     "expect": {"display_names": {"user_005": "Sam R.", "user_006": "Sam C."}},
     "why": "two Sams in one plan get disambiguated display names"},
]

# ── People-resolution scenarios ──────────────────────────────────────────────

PEOPLE_SCENARIOS = [
    {"id": "N1", "user": "user_002", "text": "dinner with Sam",
     "expect": {"ambiguous": {"sam": ["user_005", "user_006"]}}, "why": "two friends named Sam"},
    {"id": "N2", "user": "user_002", "text": "dinner with Sam Chen",
     "expect": {"matched": ["user_006"]}, "why": "full name"},
    {"id": "N3", "user": "user_002", "text": "dinner with @samr and Minhae",
     "expect": {"matched": ["user_003", "user_005"]}, "why": "handle + unique first name"},
    {"id": "N4", "user": "user_001", "text": "dinner with Diego",
     "expect": {"matched": [], "unknown": ["Diego"]}, "why": "Diego is on SeatAll but not Alberto's friend"},
    {"id": "N5", "user": "user_007", "text": "dinner with Kai",
     "expect": {"matched": ["guest_002"]}, "why": "guest Priya knows from a shared group"},
    {"id": "N6", "user": "user_001", "text": "dinner with Kai",
     "expect": {"matched": [], "unknown": ["Kai"]}, "why": "Alberto doesn't know this Kai"},
]
