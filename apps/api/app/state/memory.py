# Legacy fallback pipeline only (SEATALL_USE_AGENT=false): the per-chat conversation dict is
# removed in the next step. Everything else that used to live here is in Postgres now:
#   - people described in chat  -> guests + plan_participants.plan_prefs (app/memory/chat_guests.py)
#   - recent contacts           -> derived from plan_participants (app/persistence/contacts.py)
#   - calendar tokens           -> calendar_connections (S16a)
GROUP_MEMORY = {}
