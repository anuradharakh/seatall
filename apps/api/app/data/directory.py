"""People and groups the agent plans with, read from Postgres (docs/DATA_MODEL.md v2).

Serves the record shapes the resolution code was written against, so callers only import
from here:
  USERS[user_id]    person: name, last_name, handle, preferences, meta, mock_calendar, friend_ids
  GUESTS            {}: guests belong to one plan (plan_invites/guests), not to the directory
  GROUPS[group_id]  group: name, aliases, type, status, owner_id, members, chat_id, recurring, norms, meta
  MOCK_USERS / MOCK_GROUPS   older flat shapes still read by user_db, group_resolver, main
IDs are UUID strings. Everything is loaded in one pass and cached for CACHE_SECONDS, which
is fine at capstone scale; tests swap in fixture data with override().
"""

import json
import os
import threading
import time
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import select

from app.db.models import CalendarConnection, Conversation, Friend, Group, GroupMember, User, UserPreferences
from app.db.session import session_scope

CACHE_SECONDS = float(os.getenv("SEATALL_DIRECTORY_CACHE_SECONDS", "30"))
# Dev-only weekly busy blocks by handle, until real Google free/busy replaces them (S16).
MOCK_CALENDARS_FILE = Path(__file__).resolve().parents[2] / "seed" / "mock_calendars.json"

# Record key -> user_preferences column (None = not stored).
PREF_COLUMNS = {
    "dietary": "dietary", "cuisines_like": "cuisines_like", "cuisines_dislike": "cuisines_dislike",
    "vibe": "vibes", "budget_tier": "budget_tier", "home_area": "home_area",
    "max_travel_minutes": None, "transport": None, "preferred_times": "preferred_times",
    "activity_interests": "activity_interests",      # what they love doing: the outing sheet's activity ids (A1)
}
RECORD_KEY = {col: key for key, col in PREF_COLUMNS.items() if col}


# ── Loading ──────────────────────────────────────────────────────────────────

def _person(u: User, p: UserPreferences | None, connected: bool, busy: list[dict], friend_ids: list[str]) -> dict:
    prefs = {key: (getattr(p, col) if p is not None and col else None) for key, col in PREF_COLUMNS.items()}
    field_meta = (p.field_meta if p is not None else None) or {}
    dates = [m["updated_at"][:10] for m in field_meta.values() if m.get("updated_at")]
    last = u.full_name[len(u.display_name):].strip() if u.full_name.startswith(u.display_name + " ") else None
    return {
        "user_id": str(u.id), "name": u.display_name, "last_name": last, "handle": u.handle,
        "email": u.email, "phone": u.phone_e164, "member_type": "seatall_member", "timezone": u.timezone,
        "preferences": prefs,
        "meta": {
            "declined": [RECORD_KEY.get(f, f) for f in (p.declined_fields if p is not None else [])],
            # onboarding / profile / chat / accepted_suggestion are all stated by the user
            "source": {RECORD_KEY.get(f, f): "inferred" if m.get("source") == "inferred" else "explicit"
                       for f, m in field_meta.items()},
            "updated_at": max(dates) if dates else None,
        },
        "mock_calendar": {"connected": connected or bool(busy), "weekly_busy": busy},
        "friend_ids": friend_ids,
    }


def _group(g: Group, members: list[GroupMember], chat_id: str | None) -> dict:
    norms = dict(g.norms or {})
    norms_source = norms.pop("source", None)  # "inferred" when SeatAll learned the norms
    return {
        "group_id": str(g.id), "name": g.name, "aliases": list(g.aliases), "status": g.status,
        "type": "recurring" if g.recurring else "friends",
        "owner_id": next((str(m.user_id) for m in members if m.role == "admin"), str(g.created_by)),
        "members": [{"user_id": str(m.user_id), "role": m.role, "status": m.status,
                     "joined_at": m.joined_at.date().isoformat() if m.joined_at else None} for m in members],
        "chat_id": chat_id, "recurring": g.recurring, "norms": norms,
        "meta": {"source": {"norms": norms_source} if norms_source else {}},
    }


def load() -> dict:
    """Read every active user and group from DATABASE_URL and build the views."""
    calendars = json.loads(MOCK_CALENDARS_FILE.read_text()) if MOCK_CALENDARS_FILE.is_file() else {}
    with session_scope() as s:
        users = s.execute(select(User, UserPreferences).outerjoin(UserPreferences)
                          .where(User.status == "active", User.deleted_at.is_(None))).all()
        connected = set(s.scalars(select(CalendarConnection.user_id).where(CalendarConnection.status == "active")))
        friends = s.execute(select(Friend.user_id, Friend.friend_id)).all()
        groups = s.scalars(select(Group)).all()
        members = s.scalars(select(GroupMember).order_by(GroupMember.role, GroupMember.joined_at, GroupMember.user_id)).all()
        chats = dict(s.execute(select(Conversation.group_id, Conversation.id).where(Conversation.kind == "group")).all())

        by_group: dict = {}
        for m in members:
            by_group.setdefault(m.group_id, []).append(m)
        # Friends shown = people you added ∪ people you share a group with (left members excluded).
        known = {u.id: set() for u, _ in users}
        for uid, fid in friends:
            if uid in known and fid in known:
                known[uid].add(fid)
        for ms in by_group.values():
            here = [m.user_id for m in ms if m.status != "left" and m.user_id in known]
            for uid in here:
                known[uid] |= {x for x in here if x != uid}

        user_recs = {str(u.id): _person(u, p, u.id in connected, calendars.get(u.handle, []),
                                        sorted(str(f) for f in known[u.id])) for u, p in users}
        group_recs = {str(g.id): _group(g, by_group.get(g.id, []), str(chats[g.id]) if g.id in chats else None)
                      for g in groups}
    return build_views(user_recs, group_recs)


def build_views(users: dict, groups: dict, guests: dict | None = None) -> dict:
    guests = guests or {}
    mock_groups = {gid: {**g, "member_ids": _active(g, users)} for gid, g in groups.items() if g["status"] == "active"}
    return {"users": users, "guests": guests, "groups": groups, "mock_groups": mock_groups,
            "mock_users": {uid: _legacy(u) for uid, u in users.items()}}


# ── Cache + live views ───────────────────────────────────────────────────────

_lock = threading.Lock()
_cache: dict = {"data": None, "at": 0.0, "override": None}


def _data() -> dict:
    if _cache["override"] is not None:
        return _cache["override"]
    with _lock:
        if _cache["data"] is None or time.monotonic() - _cache["at"] > CACHE_SECONDS:
            _cache["data"], _cache["at"] = load(), time.monotonic()
        return _cache["data"]


def refresh() -> None:
    """Drop the cache, e.g. right after a write that must be visible immediately."""
    _cache["data"] = None


@contextmanager
def override(users: dict, groups: dict, guests: dict | None = None):
    """Serve fixture records instead of the database (tests only)."""
    previous = _cache["override"]
    _cache["override"] = build_views(users, groups, guests)
    try:
        yield
    finally:
        _cache["override"] = previous


class _View(Mapping):
    """Read-only dict that always reflects the current cache."""

    def __init__(self, key: str):
        self._key = key

    def __getitem__(self, k):
        return _data()[self._key][k]

    def __iter__(self):
        return iter(_data()[self._key])

    def __len__(self):
        return len(_data()[self._key])

    def __repr__(self):
        return f"<directory.{self._key.upper()}: {len(self)} records>"


USERS, GUESTS, GROUPS = _View("users"), _View("guests"), _View("groups")
MOCK_USERS, MOCK_GROUPS = _View("mock_users"), _View("mock_groups")


def _active(group: dict, users: Mapping, include_guests: bool = False) -> list[str]:
    return [m["user_id"] for m in group["members"]
            if m["status"] == "active" and (include_guests or m["user_id"] in users)]


def active_member_ids(group: dict, include_guests: bool = False) -> list[str]:
    """Members with status 'active' (invited/left are not in the party)."""
    return _active(group, USERS, include_guests)


# ── Older flat shape ─────────────────────────────────────────────────────────
# Flattens None and [] together; resolution.py reads USERS to keep the difference.

_TIER_TO_DOLLARS = {1: 15, 2: 35, 3: 60, 4: 100}   # round-trips with consensus._budget_tier
_DAY_NAMES = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
              "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}


def _clock12(hhmm: str) -> str:
    h, m = map(int, hhmm.split(":"))
    return f"{h % 12 or 12}{f':{m:02d}' if m else ''} {'AM' if h < 12 else 'PM'}"


def _legacy(person: dict) -> dict:
    p = person.get("preferences") or {}
    cal = person.get("mock_calendar") or {}
    return {
        "user_id": person["user_id"], "name": person["name"], "email": person.get("email"),
        "member_type": person["member_type"],
        "preferences": {
            "dietary": p.get("dietary") or [], "cuisines": p.get("cuisines_like") or [],
            "budget_per_person": _TIER_TO_DOLLARS.get(p.get("budget_tier")),
            "vibe": p.get("vibe") or [], "avoid": p.get("cuisines_dislike") or [],
        },
        "calendar": {
            "connected": bool(cal.get("connected")),
            "provider": "google" if cal.get("connected") else None,
            "mock_busy_slots": [f"{_DAY_NAMES[b['day']]} {_clock12(b['start'])} - {_clock12(b['end'])}"
                                for b in cal.get("weekly_busy", [])],
        },
    }
