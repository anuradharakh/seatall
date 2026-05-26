GROUP_MEMORY = {}

# Per-user record of who they've recently planned with.
# user_id -> list[{"user_id", "name", "ts"}], most-recent-first.
RECENT_CONTACTS = {}

# Per-user connected Google Calendar OAuth tokens.
# user_id -> {"access_token", "refresh_token", "expires_in", "acquired_at", "email", "provider"}
CALENDAR_TOKENS = {}