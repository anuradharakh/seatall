from __future__ import annotations

import json
from datetime import UTC, datetime

from seatall_mcp.auth.passwords import hash_password, new_salt
from seatall_mcp.config import Settings
from seatall_mcp.db.database import Database


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


# Copied from apps/api/app/data/mock_users.py. IDs, names, preferences,
# calendar flags, group IDs, group names and memberships remain unchanged.
API_DEMO_USERS: dict[str, dict] = {
    "user_001": {
        "name": "Alberto",
        "member_type": "seatall_member",
        "preferences": {
            "dietary": ["vegetarian"],
            "cuisines": ["Japanese", "Italian", "Indian"],
            "budget_per_person": 40,
            "vibe": ["casual", "quiet"],
            "avoid": ["seafood"],
            "max_distance_miles": 5,
        },
        "calendar": {
            "connected": True,
            "provider": "google",
            "mock_busy_slots": ["Friday 6 PM - 7 PM"],
        },
    },
    "user_002": {
        "name": "Beste",
        "member_type": "seatall_member",
        "preferences": {
            "dietary": [],
            "cuisines": ["Japanese", "Mexican", "Pizza"],
            "budget_per_person": 60,
            "vibe": ["lively", "casual"],
            "avoid": [],
            "max_distance_miles": 8,
        },
        "calendar": {
            "connected": True,
            "provider": "google",
            "mock_busy_slots": ["Saturday 1 PM - 3 PM"],
        },
    },
    "user_003": {
        "name": "Minhae",
        "member_type": "seatall_member",
        "preferences": {
            "dietary": ["vegan"],
            "cuisines": ["Thai", "Korean", "Mediterranean"],
            "budget_per_person": 35,
            "vibe": ["cozy", "quiet"],
            "avoid": ["steakhouse"],
            "max_distance_miles": 4,
        },
        "calendar": {
            "connected": False,
            "provider": None,
            "mock_busy_slots": [],
        },
    },
    "user_004": {
        "name": "Anu",
        "member_type": "seatall_member",
        "preferences": {
            "dietary": ["vegetarian"],
            "cuisines": ["Japanese", "Italian", "Indian"],
            "budget_per_person": 40,
            "vibe": ["casual", "quiet"],
            "avoid": ["seafood"],
            "max_distance_miles": 5,
        },
        "calendar": {
            "connected": True,
            "provider": "google",
            "mock_busy_slots": ["Friday 6 PM - 7 PM"],
        },
    },
    "guest_001": {
        "name": "Guest",
        "member_type": "guest",
        "preferences": {},
        "calendar": {
            "connected": False,
            "provider": None,
            "mock_busy_slots": [],
        },
    },
}

API_DEMO_GROUPS: dict[str, dict] = {
    "seatall_team": {
        "name": "SeatAll Team",
        "member_ids": ["user_001", "user_002", "user_003", "user_004"],
    },
    "dinner_duo": {
        "name": "Dinner Duo",
        "member_ids": ["user_001", "user_002"],
    },
    "veg_friends": {
        "name": "Veg Friends",
        "member_ids": ["user_001", "user_003", "user_004"],
    },
}


def seed_demo_data(database: Database, settings: Settings) -> None:
    if not settings.seed_demo_data:
        return

    now = utc_now()
    with database.transaction() as connection:
        for user_id, profile in API_DEMO_USERS.items():
            email = settings.demo_email_by_user_id[user_id]
            existing = connection.execute(
                "SELECT password_salt, password_hash FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
            salt_hex = existing["password_salt"] if existing else None
            hash_hex = existing["password_hash"] if existing else None
            if settings.reset_demo_password_on_start or not salt_hex or not hash_hex:
                salt = new_salt()
                salt_hex = salt.hex()
                hash_hex = hash_password(settings.seatall_demo_password, salt).hex()

            # Keep the stable API user_id even when the email changes later.
            connection.execute(
                """
                INSERT INTO users(
                    user_id, email, display_name, member_type, email_verified,
                    password_salt, password_hash, preferences_json, calendar_json,
                    auth_subject, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    email = excluded.email,
                    display_name = excluded.display_name,
                    member_type = excluded.member_type,
                    email_verified = 1,
                    password_salt = excluded.password_salt,
                    password_hash = excluded.password_hash,
                    preferences_json = excluded.preferences_json,
                    calendar_json = excluded.calendar_json,
                    updated_at = excluded.updated_at
                """,
                (
                    user_id,
                    email,
                    profile["name"],
                    profile["member_type"],
                    salt_hex,
                    hash_hex,
                    json.dumps(profile["preferences"]),
                    json.dumps(profile["calendar"]),
                    f"demo:{user_id}",
                    now,
                    now,
                ),
            )

        for group_id, group in API_DEMO_GROUPS.items():
            owner_user_id = group["member_ids"][0]
            connection.execute(
                """
                INSERT INTO groups(group_id, name, owner_user_id, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(group_id) DO UPDATE SET
                    name = excluded.name,
                    owner_user_id = excluded.owner_user_id
                """,
                (group_id, group["name"], owner_user_id, now),
            )
            connection.execute("DELETE FROM group_members WHERE group_id = ?", (group_id,))
            for index, member_id in enumerate(group["member_ids"]):
                connection.execute(
                    "INSERT INTO group_members(group_id, user_id, role, joined_at) VALUES (?, ?, ?, ?)",
                    (group_id, member_id, "owner" if index == 0 else "member", now),
                )
