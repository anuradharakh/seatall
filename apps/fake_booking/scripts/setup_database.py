"""Create the booking service's database role and schema (idempotent).

Run with an admin connection (BOOKING_ADMIN_DATABASE_URL). The role name and
password come from BOOKING_DATABASE_URL, so there is one source of truth.
The role owns schema `booking` and is granted nothing on `public`, so the
booking service and SeatAll cannot read each other's tables.

    python -m scripts.setup_database [admin_url app_url]
"""

import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import SCHEMA, get_url


def setup(admin_url: str | None = None, app_url: str | None = None) -> None:
    admin_url = admin_url or get_url("BOOKING_ADMIN_DATABASE_URL")
    app = make_url(app_url or get_url("BOOKING_DATABASE_URL"))
    role, password, database = app.username, app.password, app.database
    if not role or not password:
        raise RuntimeError("BOOKING_DATABASE_URL needs a user and a password.")

    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).first()
        verb = "ALTER ROLE %I WITH LOGIN PASSWORD %L" if exists else "CREATE ROLE %I LOGIN PASSWORD %L"
        conn.execute(text(conn.execute(text("SELECT format(:f, CAST(:r AS text), CAST(:p AS text))"),
                                       {"f": verb, "r": role, "p": password}).scalar_one()))
        for stmt in (
            'GRANT CONNECT ON DATABASE "%s" TO "%s"' % (database, role),
            'CREATE SCHEMA IF NOT EXISTS %s AUTHORIZATION "%s"' % (SCHEMA, role),
            'ALTER SCHEMA %s OWNER TO "%s"' % (SCHEMA, role),
            'ALTER ROLE "%s" SET search_path = %s' % (role, SCHEMA),
        ):
            conn.execute(text(stmt))
    engine.dispose()
    print(f"OK: role {role!r} owns schema {SCHEMA!r} in database {database!r}")


if __name__ == "__main__":
    setup(*sys.argv[1:3])
