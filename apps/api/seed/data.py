"""Seed data for local development and the demo — loaded by `make seed` (scripts/seed.py).

From Beste's scenario personas and groups (now tests/fixtures/mock_users.py, mock_groups.py), mapped to
docs/DATA_MODEL.md v2. Emails are not stored here: users get <handle>@example.com unless
seed/accounts.local.json (git-ignored) maps the handle to a test Gmail account.

Preference lists are tri-state: None = never answered, [] = answered "none".
`activity_interests` = what they love doing (the outing sheet's activity ids, onboarding).
`declined` = fields the user chose not to share; `inferred` = values learned by SeatAll, not stated.
Group norms with "source": "inferred" were learned from past outings and get confirmed before use.
"""

USERS = [
    {"handle": 'alberto', "name": 'Alberto', "last_name": None, "timezone": 'America/Chicago', "persona": 'complete_vegetarian',
     "prefs": {"activity_interests": ['activity_venue', 'museum_gallery_exhibit'], "dietary": ['vegetarian'], "cuisines_like": ['Japanese', 'Italian', 'Indian'], "cuisines_dislike": ['Seafood'], "vibes": ['casual', 'quiet'], "budget_tier": 2, "home_area": 'West Loop', "preferred_times": ['monday_evening', 'tuesday_evening', 'wednesday_evening', 'thursday_evening', 'friday_evening']},
     "updated": '2026-09-20', "friends": ['beste', 'minhae', 'anu', 'samchen', 'maya', 'tom', 'aisha']},
    {"handle": 'beste', "name": 'Beste', "last_name": None, "timezone": 'America/Chicago', "persona": 'complete_no_restrictions',
     "prefs": {"activity_interests": ['activity_venue', 'concert_festival', 'karaoke'], "dietary": [], "cuisines_like": ['Japanese', 'Mexican', 'Pizza'], "cuisines_dislike": [], "vibes": ['lively', 'casual'], "budget_tier": 3, "home_area": 'South Loop', "preferred_times": ['monday_evening', 'tuesday_evening', 'wednesday_evening', 'thursday_evening', 'friday_evening', 'saturday_evening', 'sunday_evening']},
     "updated": '2026-09-25', "friends": ['alberto', 'minhae', 'anu', 'sam', 'samchen', 'priya', 'diego', 'maya', 'jordan', 'aisha']},
    {"handle": 'minhae', "name": 'Minhae', "last_name": None, "timezone": 'America/Chicago', "persona": 'no_calendar_has_preferred_times',
     "prefs": {"activity_interests": ['concert_festival', 'park_beach_lakefront', 'activity_venue'], "dietary": ['vegan'], "cuisines_like": ['Thai', 'Korean', 'Mediterranean'], "cuisines_dislike": ['Steakhouse'], "vibes": ['cozy', 'quiet'], "budget_tier": 1, "home_area": 'Logan Square', "preferred_times": ['saturday_morning', 'sunday_morning', 'monday_evening', 'tuesday_evening', 'wednesday_evening', 'thursday_evening', 'friday_evening']},
     "updated": '2026-09-18', "friends": ['alberto', 'beste', 'anu', 'samchen', 'priya', 'diego', 'maya', 'jordan', 'aisha']},
    {"handle": 'anu', "name": 'Anu', "last_name": None, "timezone": 'America/Chicago', "persona": 'declined_budget',
     "prefs": {"activity_interests": ['show_theater_comedy_drag_opera', 'concert_festival'], "dietary": ['gluten_free'], "cuisines_like": ['Indian', 'Thai', 'Italian'], "cuisines_dislike": [], "vibes": ['lively'], "home_area": 'Wicker Park'},
     "declined": ['budget_tier'], "updated": '2026-09-22', "friends": ['alberto', 'beste', 'minhae', 'sam', 'samchen', 'maya', 'jordan']},
    {"handle": 'sam', "name": 'Sam', "last_name": 'Rivera', "timezone": 'America/Chicago', "persona": 'brand_new_user',
     "prefs": {},
     "friends": ['beste', 'anu', 'samchen', 'priya']},
    {"handle": 'samchen', "name": 'Sam', "last_name": 'Chen', "timezone": 'America/Chicago', "persona": 'name_collision',
     "prefs": {"dietary": ['pescatarian'], "cuisines_like": ['Seafood', 'Japanese', 'Peruvian'], "cuisines_dislike": [], "vibes": ['lively', 'trendy'], "budget_tier": 3, "home_area": 'River North', "preferred_times": ['monday_evening', 'tuesday_evening', 'wednesday_evening', 'thursday_evening', 'friday_evening', 'saturday_evening', 'sunday_evening']},
     "updated": '2026-09-10', "friends": ['alberto', 'beste', 'minhae', 'anu', 'sam', 'priya', 'diego', 'maya', 'jordan', 'aisha']},
    {"handle": 'priya', "name": 'Priya', "last_name": 'Shah', "timezone": 'America/Chicago', "persona": 'partial_profile_no_times',
     "prefs": {"dietary": ['halal']},
     "updated": '2026-09-28', "friends": ['beste', 'minhae', 'sam', 'samchen', 'diego', 'maya', 'jordan', 'aisha']},
    {"handle": 'diego', "name": 'Diego', "last_name": 'Morales', "timezone": 'America/Chicago', "persona": 'stale_inferred_prefs',
     "prefs": {"dietary": [], "cuisines_like": ['Steakhouse', 'Argentinian', 'BBQ'], "cuisines_dislike": [], "vibes": ['lively'], "budget_tier": 4, "home_area": 'Pilsen'},
     "inferred": True, "updated": '2026-02-01', "friends": ['beste', 'minhae', 'samchen', 'priya', 'maya', 'jordan', 'aisha']},
    {"handle": 'maya', "name": 'Maya', "last_name": 'Johnson', "timezone": 'America/Chicago', "persona": 'lives_far_away',
     "prefs": {"dietary": [], "cuisines_like": ['Italian', 'American'], "cuisines_dislike": ['Spicy'], "vibes": ['quiet', 'family_friendly'], "budget_tier": 2, "home_area": 'Evanston', "preferred_times": ['saturday_afternoon', 'sunday_afternoon']},
     "updated": '2026-09-05', "friends": ['alberto', 'beste', 'minhae', 'anu', 'samchen', 'priya', 'diego', 'jordan', 'aisha']},
    {"handle": 'jordan', "name": 'Jordan', "last_name": 'Lee', "timezone": 'America/New_York', "persona": 'high_budget_other_timezone',
     "prefs": {"dietary": [], "cuisines_like": ['French', 'Japanese', 'Steakhouse'], "cuisines_dislike": [], "vibes": ['upscale', 'intimate'], "budget_tier": 4, "home_area": 'Gold Coast', "preferred_times": ['monday_evening', 'tuesday_evening', 'wednesday_evening', 'thursday_evening', 'friday_evening']},
     "updated": '2026-09-12', "friends": ['beste', 'minhae', 'anu', 'samchen', 'priya', 'diego', 'maya', 'aisha']},
    {"handle": 'tom', "name": 'Tom', "last_name": 'Becker', "timezone": 'America/Chicago', "persona": 'declined_everything',
     "prefs": {},
     "declined": ['dietary', 'cuisines_like', 'cuisines_dislike', 'vibes', 'budget_tier', 'home_area', 'preferred_times'], "friends": ['alberto']},
    {"handle": 'aisha', "name": 'Aisha', "last_name": 'Bello', "timezone": 'America/Chicago', "persona": 'weekends_only_no_calendar',
     "prefs": {"dietary": ['vegetarian'], "cuisines_like": ['Ethiopian', 'Indian', 'Mediterranean'], "cuisines_dislike": [], "vibes": ['cozy'], "budget_tier": 2, "home_area": 'Rogers Park', "preferred_times": ['saturday_afternoon', 'sunday_afternoon', 'saturday_evening', 'sunday_evening']},
     "updated": '2026-09-15', "friends": ['alberto', 'beste', 'minhae', 'samchen', 'priya', 'diego', 'maya', 'jordan']},
]

GROUPS = [
    {"key": 'seatall_team', "name": 'SeatAll Team', "admin": 'beste', "status": 'active',
     "members": ['alberto', 'minhae', 'anu'],
     "aliases": ['the team', 'capstone team', 'seatall crew'], "norms": {'vibe': ['casual'], 'budget_tier': 2, 'home_area': 'South Loop', 'split': 'even'}},
    {"key": 'dinner_duo', "name": 'Dinner Duo', "admin": 'alberto', "status": 'active',
     "members": ['beste'],
     },
    {"key": 'veg_friends', "name": 'Veg Friends', "admin": 'alberto', "status": 'active',
     "members": ['minhae', 'anu'],
     "aliases": ['veggie crew', 'plant people']},
    {"key": 'new_friends', "name": 'New Friends', "admin": 'beste', "status": 'active',
     "members": ['sam', 'priya'],
     },
    {"key": 'foodie_club', "name": 'Foodie Club', "admin": 'diego', "status": 'active',
     "members": ['minhae', 'jordan'],
     "norms": {'vibe': ['trendy'], 'budget_tier': 4, 'source': 'inferred'}},
    {"key": 'college_friends', "name": 'College Friends', "admin": 'jordan', "status": 'active',
     "members": ['beste', 'samchen'],
     "aliases": ['uni friends', 'college crew'], "norms": {'home_area': 'River North'}},
    {"key": 'old_roommates', "name": 'Old Roommates', "admin": 'priya', "status": 'active',
     "members": [{"handle": 'diego', "status": 'left'}],
     },
    {"key": 'wine_thursday', "name": 'Wine Thursday 🍷', "admin": 'anu', "status": 'active',
     "members": ['beste', 'maya', {"handle": 'jordan', "status": 'invited'}],
     "aliases": ['wine night', 'thursday crew', 'wine group'], "recurring": {'day': 'thu', 'time': '19:00', 'frequency': 'weekly'}, "norms": {'vibe': ['cozy', 'wine_bar'], 'budget_tier': 3, 'home_area': 'West Loop', 'split': 'even', 'source': 'inferred'}, "messages": [('anu', '@SeatAll find us a spot for this Thursday'), ('maya', 'I can only do somewhere near the Loop this week'), ('beste', "I'm skipping wine this week, somewhere with good food too pls")]},
    {"key": 'thursday_climbing', "name": 'Thursday Climbing', "admin": 'samchen', "status": 'active',
     "members": ['anu', 'sam'],
     "aliases": ['bouldering'], "recurring": {'day': 'thu', 'time': '18:00', 'frequency': 'weekly'}, "norms": {'budget_tier': 1, 'home_area': 'Lakeview'}},
    {"key": 'climbing_club', "name": 'Climbing Club', "admin": 'beste', "status": 'active',
     "members": ['sam', 'samchen'],
     "aliases": ['climbing crew', 'gym people'], "recurring": {'day': 'tue', 'time': '18:30', 'frequency': 'weekly'}, "norms": {'vibe': ['casual'], 'budget_tier': 1, 'home_area': 'Lakeview'}, "messages": [('samchen', '@SeatAll post-climb food tuesday?'), ('sam', "I'm new here, anything works for me")]},
    {"key": 'weekend_crew', "name": 'Weekend Crew', "admin": 'aisha', "status": 'active',
     "members": ['maya', 'minhae'],
     "recurring": {'day': 'sat', 'time': '14:00', 'frequency': 'biweekly'}, "norms": {'home_area': 'Rogers Park'}},
    {"key": 'book_club', "name": 'Book Club', "admin": 'alberto', "status": 'active',
     "members": ['tom'],
     "recurring": {'day': 'wed', 'time': '19:00', 'frequency': 'monthly'}},
    {"key": 'book_club_aisha', "name": 'Book Club', "admin": 'aisha', "status": 'active',
     "members": ['maya'],
     "recurring": {'day': 'sun', 'time': '15:00', 'frequency': 'monthly'}},
    {"key": 'lunch_bunch', "name": 'Lunch Bunch', "admin": 'alberto', "status": 'active',
     "members": ['samchen', 'aisha'],
     "recurring": {'day': 'fri', 'time': '12:00', 'frequency': 'weekly'}},
    {"key": 'birthday_crew', "name": 'Birthday Crew', "admin": 'beste', "status": 'active',
     "members": ['minhae', 'samchen', 'priya', 'diego', 'maya', 'jordan', 'aisha'],
     "aliases": ["beste's birthday", 'birthday dinner'], "messages": [('beste', '@SeatAll birthday dinner for all of us on the 10th!'), ('minhae', 'vegan options please 🙏'), ('jordan', 'I land at 6pm ET that day, so later is better'), ('priya', 'needs to be halal for me')]},
    {"key": 'kai_welcome', "name": "Kai's Welcome Dinner", "admin": 'beste', "status": 'active',
     "members": ['priya'],
     },
    {"key": 'maya_farewell', "name": "Maya's Farewell", "admin": 'beste', "status": 'archived',
     "members": ['alberto', 'maya'],
     },
]


# What a new teammate gets from `make seed`: every person above plus only these four groups, with empty chats.
# (GROUPS stays the full scenario set: the tests use it, and `make seed ARGS=--all-groups` loads it.)
def _group(key: str) -> dict:
    return next(g for g in GROUPS if g["key"] == key)


# Past outings (weeks ago, place, kind of outing from the outing sheet) so a group's rhythm can be seen locally (readiness plan C7): Wine Thursday meets
# weekly on Thursdays but last went out three weeks ago (overdue); SeatAll Team goes out about monthly and it's been
# six weeks (overdue, learned); Veg Friends went out last week (on track). Done plans, never open ones.
DEMO_GROUPS = [
    {**_group("wine_thursday"), "members": ["beste", "minhae"], "messages": [],         # Anu (admin), Beste, Minhae
     "past_outings": [(3, "Avec", "bar"), (4, "Bar Ombra", "bar"), (5, "Webster's Wine Bar", "bar"), (7, "Avec", "restaurant_meal")]},
    {**_group("seatall_team"), "messages": [],                                          # Anu, Alberto, Beste (admin), Minhae
     "past_outings": [(6, "Pinstripes", "activity_venue"), (10, "Girl & the Goat", "restaurant_meal"), (14, "Kingston Mines", "bar")]},
    {**_group("veg_friends"), "messages": [],                                           # Anu, Alberto (admin), Minhae
     "past_outings": [(1, "Bloom Plant Based Kitchen", "restaurant_meal"), (5, "Handlebar", "restaurant_meal"), (9, "Majani", "restaurant_meal")]},
    {"key": "booking_ui_test", "name": "Booking UI Test", "admin": "anu", "status": "active", "members": ["minhae"]},
]
