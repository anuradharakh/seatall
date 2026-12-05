"""S2 gate: migration 0001_initial against a real Postgres (the seatall_test database).

Run from apps/api with local Postgres up (`docker compose up -d`):
    pytest tests/db -v

Skipped automatically when TEST_DATABASE_URL is unset or unreachable.
Never point TEST_DATABASE_URL at Cloud SQL — these tests drop every table.
"""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.env import load_env

load_env()

API_DIR = Path(__file__).resolve().parents[2]
TEST_URL = os.getenv("TEST_DATABASE_URL")

EXPECTED_TABLES = {
    "users", "user_sessions", "password_reset_tokens", "user_preferences", "friends",
    "calendar_connections", "consents", "groups", "group_members", "plans",
    "plan_participants", "plan_suggestions", "availability_slots", "plan_options",
    "bookings", "event_registrations", "plan_summaries", "plan_invites", "guests", "plan_votes",
    "conversations", "messages", "user_signals", "memory_suggestions", "venue_feedback",
    "notifications", "activity_events", "pending_actions", "agent_triggers", "conversation_reads", "moods",
    "plan_recaps", "plan_recap_videos", "plan_recap_candidates",
}


def _alembic_config() -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    return cfg


@pytest.fixture(scope="module")
def engine():
    if not TEST_URL:
        pytest.skip("TEST_DATABASE_URL not set")
    if "5433" in TEST_URL or "cloudsql" in TEST_URL:
        pytest.fail("TEST_DATABASE_URL looks like Cloud SQL — refusing to run destructive tests")
    eng = create_engine(TEST_URL.replace("postgresql://", "postgresql+psycopg://", 1))
    try:
        with eng.connect():
            pass
    except OperationalError:
        pytest.skip("test database not reachable — is `docker compose up -d` running?")

    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = TEST_URL  # env.py migrates whatever DATABASE_URL points at
    cfg = _alembic_config()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield eng
    command.downgrade(cfg, "base")
    if previous is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = previous
    eng.dispose()


def _user(conn, handle: str) -> uuid.UUID:
    return conn.execute(
        text(
            "INSERT INTO users (email, full_name, display_name, handle) "
            "VALUES (:e, :n, :n, :h) RETURNING id"
        ),
        {"e": f"{handle}@example.com", "n": handle.title(), "h": handle},
    ).scalar_one()


def _expect_violation(engine, sql: str, params: dict | None = None):
    with engine.connect() as conn:
        trans = conn.begin()
        with pytest.raises(IntegrityError):
            conn.execute(text(sql), params or {})
        trans.rollback()


def test_all_tables_created(engine):
    tables = set(inspect(engine).get_table_names())
    assert EXPECTED_TABLES <= tables
    assert tables - EXPECTED_TABLES == {"alembic_version"}


def test_extensions_enabled(engine):
    with engine.connect() as conn:
        names = set(conn.execute(text("SELECT extname FROM pg_extension")).scalars())
    assert {"pgcrypto", "citext", "vector"} <= names


def test_happy_path_rows(engine):
    """A user, a group with one admin, a plan with an organizer, a group conversation and a message."""
    with engine.begin() as conn:
        anu = _user(conn, "anu_t1")
        beste = _user(conn, "beste_t1")
        conn.execute(text("INSERT INTO user_preferences (user_id, dietary) VALUES (:u, '{}')"), {"u": anu})
        group = conn.execute(
            text("INSERT INTO groups (name, created_by) VALUES ('Team', :u) RETURNING id"), {"u": anu}
        ).scalar_one()
        conn.execute(
            text("INSERT INTO group_members (group_id, user_id, role, status) VALUES (:g, :a, 'admin', 'active'), (:g, :b, 'member', 'active')"),
            {"g": group, "a": anu, "b": beste},
        )
        plan = conn.execute(
            text("INSERT INTO plans (organizer_id, group_id, status) VALUES (:u, :g, 'planning') RETURNING id"),
            {"u": anu, "g": group},
        ).scalar_one()
        conn.execute(
            text("INSERT INTO plan_participants (plan_id, user_id, is_organizer, response_status) VALUES (:p, :a, true, 'accepted'), (:p, :b, false, 'pending')"),
            {"p": plan, "a": anu, "b": beste},
        )
        convo = conn.execute(
            text("INSERT INTO conversations (kind, group_id) VALUES ('group', :g) RETURNING id"), {"g": group}
        ).scalar_one()
        msg_id = conn.execute(
            text("INSERT INTO messages (conversation_id, sender_type, sender_user_id, text) VALUES (:c, 'user', :u, 'hi') RETURNING id"),
            {"c": convo, "u": beste},
        ).scalar_one()
        assert msg_id >= 1
        prefs = conn.execute(text("SELECT dietary, cuisines_like FROM user_preferences WHERE user_id = :u"), {"u": anu}).one()
        assert prefs.dietary == [] and prefs.cuisines_like is None  # '{}' = "none", NULL = never answered


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO users (email, full_name, display_name, handle) VALUES ('x@example.com', 'X', 'X', 'Bad Handle!')",
        "INSERT INTO users (email, full_name, display_name, handle, phone_e164) VALUES ('y@example.com', 'Y', 'Y', 'yyy', '312-555')",
    ],
)
def test_user_constraints(engine, sql):
    _expect_violation(engine, sql)


def test_friends_one_sided_no_request_flow(engine):
    with engine.begin() as conn:
        a = _user(conn, "friend_a")
        b = _user(conn, "friend_b")
        conn.execute(
            text("INSERT INTO friends (user_id, friend_id, source) VALUES (:a, :b, 'contacts')"),
            {"a": a, "b": b},
        )
        cols = {c["name"] for c in inspect(engine).get_columns("friends")}
    assert "status" not in cols and "requested_by" not in cols
    _expect_violation(engine, "INSERT INTO friends (user_id, friend_id, source) VALUES (:a, :a, 'handle')", {"a": a})
    _expect_violation(engine, "INSERT INTO friends (user_id, friend_id, source) VALUES (:b, :a, 'request')", {"a": a, "b": b})


def test_one_admin_per_group(engine):
    with engine.begin() as conn:
        a = _user(conn, "admin_a")
        b = _user(conn, "admin_b")
        g = conn.execute(text("INSERT INTO groups (name, created_by) VALUES ('G', :u) RETURNING id"), {"u": a}).scalar_one()
        conn.execute(text("INSERT INTO group_members (group_id, user_id, role) VALUES (:g, :u, 'admin')"), {"g": g, "u": a})
    _expect_violation(
        engine,
        "INSERT INTO group_members (group_id, user_id, role) VALUES (:g, :u, 'admin')",
        {"g": g, "u": b},
    )


def test_plan_and_participant_constraints(engine):
    with engine.begin() as conn:
        u = _user(conn, "planner")
        p = conn.execute(text("INSERT INTO plans (organizer_id) VALUES (:u) RETURNING id"), {"u": u}).scalar_one()
    # budget tier must be 1–4
    _expect_violation(engine, "INSERT INTO plans (organizer_id, budget_tier) VALUES (:u, 5)", {"u": u})
    # end must be after start
    _expect_violation(
        engine,
        "INSERT INTO plans (organizer_id, start_at, end_at) VALUES (:u, now(), now() - interval '1 hour')",
        {"u": u},
    )
    # participant must be exactly one of user / guest
    _expect_violation(engine, "INSERT INTO plan_participants (plan_id) VALUES (:p)", {"p": p})
    # RSVP vocabulary has no 'maybe'
    _expect_violation(
        engine,
        "INSERT INTO plan_participants (plan_id, user_id, response_status) VALUES (:p, :u, 'maybe')",
        {"p": p, "u": u},
    )


def test_conversation_and_message_constraints(engine):
    with engine.begin() as conn:
        u = _user(conn, "chatter")
    # an assistant conversation needs an owner
    _expect_violation(engine, "INSERT INTO conversations (kind) VALUES ('assistant')")
    with engine.begin() as conn:
        c = conn.execute(
            text("INSERT INTO conversations (kind, owner_user_id) VALUES ('assistant', :u) RETURNING id"), {"u": u}
        ).scalar_one()
    # only one assistant conversation per user
    _expect_violation(engine, "INSERT INTO conversations (kind, owner_user_id) VALUES ('assistant', :u)", {"u": u})
    # a user message needs a sender
    _expect_violation(engine, "INSERT INTO messages (conversation_id, sender_type, text) VALUES (:c, 'user', 'x')", {"c": c})
    # a message needs text or a card
    _expect_violation(engine, "INSERT INTO messages (conversation_id, sender_type) VALUES (:c, 'agent')", {"c": c})


def test_votes_one_per_person_same_plan_and_leading_option(engine):
    """Advisory voting: one vote per participant, changeable, and only for this plan's options."""
    with engine.begin() as conn:
        org = _user(conn, "vote_org")
        mem = _user(conn, "vote_mem")
        plan = conn.execute(text("INSERT INTO plans (organizer_id) VALUES (:u) RETURNING id"), {"u": org}).scalar_one()
        other_plan = conn.execute(text("INSERT INTO plans (organizer_id) VALUES (:u) RETURNING id"), {"u": org}).scalar_one()
        p_org = conn.execute(
            text("INSERT INTO plan_participants (plan_id, user_id, is_organizer, response_status) VALUES (:p, :u, true, 'accepted') RETURNING id"),
            {"p": plan, "u": org},
        ).scalar_one()
        p_mem = conn.execute(
            text("INSERT INTO plan_participants (plan_id, user_id, response_status) VALUES (:p, :u, 'accepted') RETURNING id"),
            {"p": plan, "u": mem},
        ).scalar_one()

        def option(plan_id, ext, rank):
            return conn.execute(
                text(
                    "INSERT INTO plan_options (plan_id, source, external_id, name, rank, match_score, snapshot) "
                    "VALUES (:p, 'google_places', :e, :e, :r, 80, '{}'::jsonb) RETURNING id"
                ),
                {"p": plan_id, "e": ext, "r": rank},
            ).scalar_one()

        opt1, opt2 = option(plan, "place_1", 1), option(plan, "place_2", 2)
        foreign_opt = option(other_plan, "place_x", 1)

        conn.execute(
            text("INSERT INTO plan_votes (plan_id, participant_id, option_id) VALUES (:p, :a, :o1), (:p, :b, :o2)"),
            {"p": plan, "a": p_org, "b": p_mem, "o1": opt1, "o2": opt2},
        )
        # changing a vote = upsert on (plan_id, participant_id)
        conn.execute(
            text(
                "INSERT INTO plan_votes (plan_id, participant_id, option_id) VALUES (:p, :b, :o1) "
                "ON CONFLICT (plan_id, participant_id) DO UPDATE SET option_id = EXCLUDED.option_id, updated_at = now()"
            ),
            {"p": plan, "b": p_mem, "o1": opt1},
        )
        leading = conn.execute(
            text("SELECT option_id, count(*) AS n FROM plan_votes WHERE plan_id = :p GROUP BY option_id ORDER BY n DESC LIMIT 1"),
            {"p": plan},
        ).one()
        assert leading.option_id == opt1 and leading.n == 2

    # a vote for another plan's option is rejected by the composite FK
    _expect_violation(
        engine,
        "UPDATE plan_votes SET option_id = :o WHERE plan_id = :p AND participant_id = :a",
        {"o": foreign_opt, "p": plan, "a": p_org},
    )


def test_downgrade_then_upgrade_again(engine):
    cfg = _alembic_config()
    command.downgrade(cfg, "base")
    assert not (EXPECTED_TABLES & set(inspect(engine).get_table_names()))
    command.upgrade(cfg, "head")
    assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())
