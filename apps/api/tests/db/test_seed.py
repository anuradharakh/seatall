"""S4 gate: seed data loads into a fresh schema, is idempotent, and keeps the personas.

Run with local Postgres up:  make test-db
Uses TEST_DATABASE_URL (seatall_test) — never Cloud SQL.
"""

from sqlalchemy import text


def _one(eng, sql, **params):
    with eng.connect() as conn:
        return conn.execute(text(sql), params).one()


def test_counts_and_idempotent(seeded):
    eng, first, second = seeded
    assert first == second
    assert first["users"] == 12 and first["user_preferences"] == 12
    assert first["groups"] == 17
    assert first["conversations"] == 17 + 12        # one per group + one assistant chat per user
    assert first["messages"] == 9


def test_no_real_emails_without_overrides(seeded):
    eng, _, _ = seeded
    row = _one(eng, "SELECT count(*) AS n FROM users WHERE email NOT LIKE '%@example.com'")
    assert row.n == 0


def test_one_admin_per_group_and_owner_is_admin(seeded):
    eng, _, _ = seeded
    row = _one(eng, "SELECT count(*) AS n FROM groups g WHERE (SELECT count(*) FROM group_members m WHERE m.group_id = g.id AND m.role = 'admin') <> 1")
    assert row.n == 0
    team = _one(eng, "SELECT u.handle FROM groups g JOIN group_members m ON m.group_id = g.id AND m.role = 'admin' JOIN users u ON u.id = m.user_id WHERE g.name = 'SeatAll Team'")
    assert team.handle == "beste"


def test_personas_keep_tri_state_preferences(seeded):
    eng, _, _ = seeded
    minhae = _one(eng, "SELECT p.dietary, p.budget_tier FROM user_preferences p JOIN users u ON u.id = p.user_id WHERE u.handle = 'minhae'")
    assert minhae.dietary == ["vegan"] and minhae.budget_tier == 1
    beste = _one(eng, "SELECT p.dietary FROM user_preferences p JOIN users u ON u.id = p.user_id WHERE u.handle = 'beste'")
    assert beste.dietary == []                                  # answered "no restrictions"
    anu = _one(eng, "SELECT p.budget_tier, p.declined_fields FROM user_preferences p JOIN users u ON u.id = p.user_id WHERE u.handle = 'anu'")
    assert anu.budget_tier is None and "budget_tier" in anu.declined_fields   # declined budget
    sam = _one(eng, "SELECT p.dietary, p.cuisines_like FROM user_preferences p JOIN users u ON u.id = p.user_id WHERE u.handle = 'sam'")
    assert sam.dietary is None and sam.cuisines_like is None  # brand-new user: never answered


def test_two_sams_distinguishable(seeded):
    eng, _, _ = seeded
    row = _one(eng, "SELECT count(*) AS n, count(DISTINCT handle) AS h FROM users WHERE display_name = 'Sam'")
    assert row.n == 2 and row.h == 2


def test_group_aliases_and_structured_norms(seeded):
    eng, _, _ = seeded
    g = _one(eng, "SELECT aliases, norms FROM groups WHERE name LIKE 'Wine Thursday%'")
    assert "wine night" in g.aliases
    assert g.norms["budget_tier"] == 3 and g.norms["home_area"] == "West Loop"


def test_archived_group_and_mentions(seeded):
    eng, _, _ = seeded
    assert _one(eng, "SELECT status FROM groups WHERE name = 'Maya''s Farewell'").status == "archived"
    assert _one(eng, "SELECT count(*) AS n FROM messages WHERE mentions_agent").n >= 1
