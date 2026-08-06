GROUP_MEMORY = {}

# Per-user record of who they've recently planned with.
# user_id -> list[{"user_id", "name", "ts"}], most-recent-first.
RECENT_CONTACTS = {}

# Calendar OAuth tokens now persist in SQLite (app/persistence/tokens.py) so a
# connection survives restarts — they are no longer held in memory here.

# Preferences the user has stated in chat for people NOT on SeatAll, so we can fold
# them into a plan even though they have no profile.
# group_id -> { name_lower: {"name", "cuisines", "dietary", "avoid", "budget_per_person"} }
GUEST_PREFS = {}