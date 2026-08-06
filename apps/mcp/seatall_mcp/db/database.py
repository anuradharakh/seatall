from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Iterator


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT,
    member_type TEXT NOT NULL DEFAULT 'seatall_member',
    email_verified INTEGER NOT NULL DEFAULT 0,
    password_salt TEXT,
    password_hash TEXT,
    preferences_json TEXT NOT NULL DEFAULT '{}',
    calendar_json TEXT NOT NULL DEFAULT '{}',
    auth_subject TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS groups (
    group_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    owner_user_id TEXT NOT NULL REFERENCES users(user_id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS group_members (
    group_id TEXT NOT NULL REFERENCES groups(group_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'member',
    joined_at TEXT NOT NULL,
    PRIMARY KEY (group_id, user_id)
);

CREATE TABLE IF NOT EXISTS plans (
    plan_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    organizer_user_id TEXT NOT NULL REFERENCES users(user_id),
    group_id TEXT REFERENCES groups(group_id),
    activity_type TEXT NOT NULL,
    location TEXT NOT NULL,
    start_at TEXT,
    end_at TEXT,
    budget_per_person REAL,
    notes TEXT,
    status TEXT NOT NULL,
    selected_option_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plan_participants (
    plan_id TEXT NOT NULL REFERENCES plans(plan_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    response_status TEXT NOT NULL DEFAULT 'pending',
    added_at TEXT NOT NULL,
    PRIMARY KEY (plan_id, user_id)
);

CREATE TABLE IF NOT EXISTS availability_slots (
    slot_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES plans(plan_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plan_preferences (
    plan_id TEXT NOT NULL REFERENCES plans(plan_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    preferences_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (plan_id, user_id)
);

CREATE TABLE IF NOT EXISTS plan_options (
    option_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES plans(plan_id) ON DELETE CASCADE,
    created_by_user_id TEXT NOT NULL REFERENCES users(user_id),
    title TEXT NOT NULL,
    option_type TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS votes (
    plan_id TEXT NOT NULL REFERENCES plans(plan_id) ON DELETE CASCADE,
    option_id TEXT NOT NULL REFERENCES plan_options(option_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    vote TEXT NOT NULL,
    comment TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (plan_id, option_id, user_id)
);

CREATE TABLE IF NOT EXISTS oauth_clients (
    client_id TEXT PRIMARY KEY,
    client_name TEXT,
    redirect_uris_json TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS oauth_login_requests (
    request_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES oauth_clients(client_id) ON DELETE CASCADE,
    redirect_uri TEXT NOT NULL,
    scope TEXT NOT NULL,
    state TEXT,
    code_challenge TEXT NOT NULL,
    resource TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT
);

CREATE TABLE IF NOT EXISTS oauth_authorization_codes (
    code_hash TEXT PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES oauth_clients(client_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    redirect_uri TEXT NOT NULL,
    scope TEXT NOT NULL,
    code_challenge TEXT NOT NULL,
    resource TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT
);

CREATE TABLE IF NOT EXISTS oauth_access_tokens (
    token_hash TEXT PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES oauth_clients(client_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    scope TEXT NOT NULL,
    resource TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_group_members_user ON group_members(user_id);
CREATE INDEX IF NOT EXISTS idx_plan_participants_user ON plan_participants(user_id);
CREATE INDEX IF NOT EXISTS idx_availability_plan_user ON availability_slots(plan_id, user_id);
CREATE INDEX IF NOT EXISTS idx_options_plan ON plan_options(plan_id);
CREATE INDEX IF NOT EXISTS idx_votes_plan_option ON votes(plan_id, option_id);
CREATE INDEX IF NOT EXISTS idx_oauth_tokens_user ON oauth_access_tokens(user_id);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_lock = Lock()
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            with self.connect() as connection:
                connection.executescript(SCHEMA)
                self._apply_legacy_user_migrations(connection)
                self._apply_legacy_oauth_migrations(connection)
            self._initialized = True

    @staticmethod
    def _apply_legacy_user_migrations(connection: sqlite3.Connection) -> None:
        existing = {
            row["name"] for row in connection.execute("PRAGMA table_info(users)").fetchall()
        }
        additions = {
            "member_type": "TEXT NOT NULL DEFAULT 'seatall_member'",
            "email_verified": "INTEGER NOT NULL DEFAULT 0",
            "password_salt": "TEXT",
            "password_hash": "TEXT",
            "preferences_json": "TEXT NOT NULL DEFAULT '{}'",
            "calendar_json": "TEXT NOT NULL DEFAULT '{}'",
            "updated_at": "TEXT",
        }
        for name, definition in additions.items():
            if name not in existing:
                connection.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")


    @staticmethod
    def _apply_legacy_oauth_migrations(connection: sqlite3.Connection) -> None:
        existing = {
            row["name"] for row in connection.execute("PRAGMA table_info(oauth_clients)").fetchall()
        }
        if "metadata_json" not in existing:
            connection.execute(
                "ALTER TABLE oauth_clients ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'"
            )

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except Exception:
                connection.rollback()
                raise
            else:
                connection.commit()
