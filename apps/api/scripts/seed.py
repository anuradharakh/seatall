"""Load seed/data.py into DATABASE_URL — `make seed` (idempotent: fixed IDs + upserts).

Refuses any database other than local Postgres unless --allow-remote (Cloud SQL promotion, after a backup).
Loads every person and the 4 demo groups (Wine Thursday, SeatAll Team, Veg Friends, Booking UI Test); --all-groups
loads the 17 scenario groups used by the tests. Emails come from seed/accounts.local.json (git-ignored) or default to <handle>@example.com.
"""

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import make_url

from app.db.models import (Conversation, Friend, Group, GroupMember, Message, Plan, PlanOption, PlanParticipant, User,
                           UserPreferences)
from app.db.session import get_database_url, session_scope
from app.env import load_env
from app.security.passwords import hash_password, verify_password
from seed.data import DEMO_GROUPS, GROUPS, USERS

ACCOUNTS_FILE = Path(__file__).resolve().parents[1] / "seed" / "accounts.local.json"
NS = uuid.UUID("5ea7a11c-0000-4000-8000-000000000001")  # fixed namespace → same IDs everywhere
# The people who can sign in (the five teammates: three personal Gmail accounts and two shared test accounts). The other seeded people are
# invented and have no password, so nobody can sign in as them. They all share SEATALL_PASSWORD from apps/api/.env; only its hash is stored.
LOGIN_HANDLES = ("alberto", "anu", "beste", "minhae", "sam")
MIN_PASSWORD = 8
PREF_FIELDS = ["dietary", "cuisines_like", "cuisines_dislike", "vibes", "budget_tier", "home_area", "preferred_times",
               "activity_interests"]


def sid(kind: str, key: str) -> uuid.UUID:
    return uuid.uuid5(NS, f"{kind}:{key}")


def upsert(session, model, rows: list[dict], key: list[str]) -> None:
    stmt = insert(model).values(rows)
    session.execute(stmt.on_conflict_do_update(index_elements=key, set_={c: stmt.excluded[c] for c in rows[0] if c not in key}))


def preferences(u: dict) -> dict:
    p = {f: u["prefs"].get(f) for f in PREF_FIELDS}
    source = "inferred" if u.get("inferred") else "onboarding"
    return {
        "user_id": sid("user", u["handle"]), **p,
        "home_city": "Chicago" if p["home_area"] else None,
        "declined_fields": u.get("declined", []),
        "field_meta": {f: {"source": source, "updated_at": u.get("updated")} for f in PREF_FIELDS if p[f] is not None},
    }


def seed(emails: dict[str, str], groups: list[dict] | None = None) -> dict[str, int]:
    """Load every person and the given groups (the full scenario set by default; `make seed` passes DEMO_GROUPS)."""
    groups = GROUPS if groups is None else groups
    with session_scope() as s:
        upsert(s, User, [{
            "id": sid("user", u["handle"]), "handle": u["handle"],
            "email": emails.get(u["handle"], f"{u['handle']}@example.com"),
            "full_name": " ".join(filter(None, [u["name"], u["last_name"]])), "display_name": u["name"],
            "timezone": u["timezone"],
        } for u in USERS], ["id"])
        upsert(s, UserPreferences, [preferences(u) for u in USERS], ["user_id"])
        upsert(s, Friend, [{"user_id": sid("user", u["handle"]), "friend_id": sid("user", f), "source": "contacts"}
                           for u in USERS for f in u["friends"]], ["user_id", "friend_id"])
        upsert(s, Conversation, [{"id": sid("assistant", u["handle"]), "kind": "assistant",
                                  "owner_user_id": sid("user", u["handle"])} for u in USERS], ["id"])

        now = datetime.now(timezone.utc)
        for g in groups:
            gid, cid = sid("group", g["key"]), sid("group-chat", g["key"])
            upsert(s, Group, [{"id": gid, "name": g["name"], "status": g["status"], "aliases": g.get("aliases", []),
                               "recurring": g.get("recurring"), "norms": g.get("norms", {}),
                               "created_by": sid("user", g["admin"])}], ["id"])
            members = [{"handle": g["admin"], "role": "admin"}] + [m if isinstance(m, dict) else {"handle": m} for m in g["members"]]
            upsert(s, GroupMember, [{
                "group_id": gid, "user_id": sid("user", m["handle"]), "role": m.get("role", "member"),
                "status": m.get("status", "active"),
                "joined_at": None if m.get("status") == "invited" else now,
                "left_at": now if m.get("status") == "left" else None,
            } for m in members], ["group_id", "user_id"])
            upsert(s, Conversation, [{"id": cid, "kind": "group", "group_id": gid}], ["id"])
            if g.get("messages"):
                start = datetime(2026, 10, 1, 18, tzinfo=timezone.utc)
                upsert(s, Message, [{
                    "conversation_id": cid, "sender_type": "user", "sender_user_id": sid("user", who), "text": text,
                    "mentions_agent": "@seatall" in text.lower(), "client_msg_id": sid("msg", f"{g['key']}:{i}"),
                    "created_at": start + timedelta(minutes=i),
                } for i, (who, text) in enumerate(g["messages"])], ["conversation_id", "client_msg_id"])

            past_outings(s, g, [m["handle"] for m in members if m.get("status", "active") == "active"], now)

        tables = {"users": User, "user_preferences": UserPreferences, "friends": Friend, "groups": Group,
                  "group_members": GroupMember, "conversations": Conversation, "messages": Message}
        return {name: s.scalar(select(func.count()).select_from(m)) for name, m in tables.items()}


def set_login_passwords(password: str) -> list[str]:
    """Give each LOGIN_HANDLES person a password hash for `password` (re-hashed only when it differs). Returns the handles changed."""
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"SEATALL_PASSWORD must be at least {MIN_PASSWORD} characters")
    changed = []
    with session_scope() as s:
        for user in s.scalars(select(User).where(User.handle.in_(LOGIN_HANDLES))):
            if not verify_password(password, user.password_hash):
                user.password_hash = hash_password(password)
                user.failed_login_count, user.locked_until = 0, None
                changed.append(user.handle)
    return changed


WEEKDAY = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def past_outings(s, g: dict, handles: list[str], now: datetime) -> None:
    """A demo group's past outings as done plans (status completed), on the group's usual day when it has one, so its
    rhythm shows locally. Fixed ids: running the seed again updates them instead of adding more."""
    from zoneinfo import ZoneInfo
    day = WEEKDAY.get(((g.get("recurring") or {}).get("day") or "").lower())
    for i, (weeks, venue, *kind) in enumerate(g.get("past_outings", [])):
        when = (now - timedelta(weeks=weeks)).astimezone(ZoneInfo("America/Chicago"))
        if day is not None:
            when -= timedelta(days=(when.weekday() - day) % 7)            # back to that week's usual day
        start = when.replace(hour=19, minute=0, second=0, microsecond=0)
        pid, oid, key = sid("past-plan", f"{g['key']}:{i}"), sid("past-option", f"{g['key']}:{i}"), f"demo-past-{g['key']}-{i}"
        upsert(s, Plan, [{"id": pid, "thread_id": key, "organizer_id": sid("user", g["admin"]), "group_id": sid("group", g["key"]),
                          "status": "completed", "start_at": start, "title": venue, "party_size": len(handles),
                          "subcategory": kind[0] if kind else None}], ["id"])
        upsert(s, PlanOption, [{"id": oid, "plan_id": pid, "source": "google_places", "external_id": key, "name": venue,
                                "rank": 1, "match_score": 90, "snapshot": {"name": venue}}], ["id"])
        s.execute(Plan.__table__.update().where(Plan.id == pid).values(selected_option_id=oid))
        upsert(s, PlanParticipant, [{"id": sid("past-part", f"{g['key']}:{i}:{h}"), "plan_id": pid, "user_id": sid("user", h),
                                     "is_organizer": h == g["admin"], "response_status": "accepted", "responded_at": start,
                                     "seen_at": start} for h in handles], ["id"])


def load_emails() -> dict[str, str]:
    """handle -> Google account from the git-ignored accounts file (empty when there is none)."""
    emails = json.loads(ACCOUNTS_FILE.read_text()) if ACCOUNTS_FILE.is_file() else {}
    emails = {k: v for k, v in emails.items() if not k.startswith("_")}
    unknown = set(emails) - {u["handle"] for u in USERS}
    if unknown:
        print(f"WARNING: unknown handles in accounts.local.json (ignored): {', '.join(sorted(unknown))}")
    return emails


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-remote", action="store_true", help="allow a non-local database (Cloud SQL)")
    parser.add_argument("--all-groups", action="store_true", help="load the 17 scenario groups instead of the 4 demo groups")
    args = parser.parse_args()
    load_env()

    url = make_url(get_database_url())
    if not (url.host in ("localhost", "127.0.0.1") and (url.port or 5432) == 5432) and not args.allow_remote:
        print(f"Refusing to seed {url.host}:{url.port}/{url.database} — not the local database (use --allow-remote).")
        return 1

    emails = load_emails()
    groups = GROUPS if args.all_groups else DEMO_GROUPS

    print(f"Seeding {url.host}:{url.port}/{url.database} — {len(emails)} test Gmail account(s)")
    if not emails:
        print("  (no apps/api/seed/accounts.local.json: everyone gets <handle>@example.com. Run `make accounts` to set it up.)")
    for name, n in seed(emails, groups).items():
        print(f"  {name:<17} {n}")
    password = os.getenv("SEATALL_PASSWORD")
    if password:
        changed = set_login_passwords(password)
        print(f"  sign-in: {', '.join(LOGIN_HANDLES)} use SEATALL_PASSWORD ({len(changed)} updated)")
    else:
        print("  sign-in: SEATALL_PASSWORD is not set in apps/api/.env, so nobody can sign in yet.")
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
