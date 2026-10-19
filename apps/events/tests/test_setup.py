"""The role and schema exist, are isolated from SeatAll's tables, and can see the vector type."""

from sqlalchemy import text


def test_role_owns_its_schema_and_nothing_in_public(events_db):
    with events_db.connect() as c:
        assert c.execute(text("SELECT current_user")).scalar() == "events_app"
        owner = c.execute(text("SELECT schema_owner FROM information_schema.schemata WHERE schema_name = 'events'")).scalar()
        assert owner == "events_app"
        # No table in `public` (SeatAll's, whether or not they exist right now) is readable by this role.
        readable = c.execute(text(
            "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' "
            "AND has_table_privilege('events_app', format('%I.%I', schemaname, tablename), 'SELECT')")).scalar()
        assert readable == 0


def test_search_path_puts_events_first_and_vector_resolves(events_db):
    with events_db.connect() as c:
        assert c.execute(text("SHOW search_path")).scalar().replace(" ", "") == "events,public"
        assert c.execute(text("SELECT '[1,2,3]'::vector(3)::text")).scalar() == "[1,2,3]"
