"""Empty the local database of plans and chats and reload the demo groups — `make reset-demo`.

Keeps people, their preferences, friends and connected calendars. Deletes every plan (and its votes,
bookings, RSVPs, suggestions), every chat message, every group, the agent's short-term memory, alerts, and the
demo booking provider's reservations (if it is running). Then it seeds the 4 demo groups with empty chats.
Local database only.
"""

import os
import sys

import requests
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.db.session import get_database_url, session_scope
from scripts.seed import load_emails, seed
from seed.data import DEMO_GROUPS

# Children before parents. Plans cascade to their votes, bookings, RSVPs, suggestions and pending actions.
STEPS = [
    "DELETE FROM notifications",
    "DELETE FROM activity_events",
    "DELETE FROM messages",
    "DELETE FROM conversations WHERE kind <> 'assistant'",
    "DELETE FROM plans",
    "DELETE FROM guests",
    "DELETE FROM groups",
]
AGENT_MEMORY = ["langgraph.checkpoint_writes", "langgraph.checkpoint_blobs", "langgraph.checkpoints"]


def reset_booking_provider() -> str:
    url, key = os.getenv("BOOKING_PROVIDER_URL", "http://localhost:8090"), os.getenv("BOOKING_PROVIDER_KEY")
    try:
        r = requests.post(url.rstrip("/") + "/v1/debug/reset", headers={"X-Service-Key": key} if key else {}, timeout=5)
        return "booking provider emptied" if r.ok else f"booking provider answered {r.status_code} (not emptied)"
    except requests.RequestException:
        return "booking provider not running (its reservations were left as they are)"


def main() -> int:
    url = make_url(get_database_url())
    if url.host not in ("localhost", "127.0.0.1") or (url.port or 5432) != 5432:
        print(f"Refusing: {url.host}:{url.port}/{url.database} is not the local database.")
        return 1
    with session_scope() as s:
        for step in STEPS:
            s.execute(text(step))
        for table in AGENT_MEMORY:
            if s.scalar(text("SELECT to_regclass(:t)"), {"t": table}):
                s.execute(text(f"DELETE FROM {table}"))
    print("Plans, chats, groups and the agent's short-term memory removed.")
    for name, n in seed(load_emails(), DEMO_GROUPS).items():
        print(f"  {name:<17} {n}")
    print(reset_booking_provider())
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
