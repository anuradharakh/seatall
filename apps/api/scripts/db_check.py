"""Check that the API can reach the database configured in DATABASE_URL.

Usage (from apps/api):
    python -m scripts.db_check
"""

import sys

from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.db.session import get_database_url, get_engine


def main() -> int:
    try:
        url = make_url(get_database_url())
    except RuntimeError as exc:
        print(f"FAILED: {exc}")
        return 1
    print(f"Connecting to {url.host}:{url.port}/{url.database} as {url.username} ...")
    try:
        with get_engine().connect() as conn:
            version = conn.execute(text("SHOW server_version")).scalar_one()
            available = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT name FROM pg_available_extensions "
                        "WHERE name IN ('vector', 'citext', 'pgcrypto')"
                    )
                )
            }
    except Exception as exc:  # noqa: BLE001 - print a friendly message for any failure
        print(f"FAILED: {exc}")
        return 1

    print(f"OK: PostgreSQL {version}")
    for ext in ("vector", "citext", "pgcrypto"):
        print(f"  extension {ext:<9} {'available' if ext in available else 'MISSING'}")
    return 0 if len(available) == 3 else 2


if __name__ == "__main__":
    sys.exit(main())
