"""Create the five sign-in accounts in the database DATABASE_URL points at — the one-off for Cloud SQL (S12d).

Alberto, Beste, Minhae, Anu and Sam. Run it once after `make migrate` (nothing else is seeded in production), and again
whenever the shared password or an email changes. It never seeds the invented demo people.

  DATABASE_URL=<Cloud SQL through the Auth Proxy> python -m scripts.create_accounts [--dry-run]

- The password is asked for twice and never read from apps/api/.env (that one is the local dev password), the command
  line or the environment, so it is not in shell history. Only its argon2id hash is stored. Keep the password itself in
  a password manager; it is not committed anywhere.
- Emails come from seed/accounts.local.json (git-ignored): one line per handle, the real address each person signs in
  with. Real emails never go into a committed file.
- Safe to run again: a missing account is created (with its private SeatAll chat and the others as friends), an existing
  one keeps its data and only gets the new password or email. A changed password signs that person out everywhere.
"""

import argparse
import getpass
import re
import sys

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import make_url

from app.db.models import Conversation, Friend, User, UserSession
from app.db.session import get_database_url, session_scope
from app.env import load_env
from app.security.passwords import hash_password, verify_password
from scripts.seed import LOGIN_HANDLES, load_emails, sid
from seed.data import USERS

MIN_PASSWORD = 12                       # production is stricter than the local seed's 8
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def create_accounts(emails: dict[str, str], password: str, people: dict[str, dict] | None = None) -> dict[str, str]:
    """Create or update one account per handle in `emails`. Returns handle -> "created" | "updated" | "unchanged".
    `people` gives each handle's name and timezone (default: the seed's people)."""
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"The password needs at least {MIN_PASSWORD} characters")
    people = people or {u["handle"]: u for u in USERS}
    missing = set(emails) - set(people)
    if missing:
        raise ValueError(f"No name on file for: {', '.join(sorted(missing))}")
    result = {}
    with session_scope() as s:
        for handle, email in emails.items():
            person = people[handle]
            user = s.scalar(select(User).where(User.handle == handle))
            if user is None:
                user = User(id=sid("user", handle), handle=handle, email=email, password_hash=hash_password(password),
                            full_name=" ".join(filter(None, [person["name"], person.get("last_name")])),
                            display_name=person["name"], timezone=person.get("timezone") or "America/Chicago")
                s.add(user)
                s.flush()
                s.add(Conversation(id=sid("assistant", handle), kind="assistant", owner_user_id=user.id))
                result[handle] = "created"
                continue
            changed = False
            if str(user.email).lower() != email.lower():
                user.email, changed = email, True
            if not verify_password(password, user.password_hash):
                user.password_hash, changed = hash_password(password), True
                s.execute(delete(UserSession).where(UserSession.user_id == user.id))      # the old password's sessions end
            user.failed_login_count, user.locked_until = 0, None
            result[handle] = "updated" if changed else "unchanged"
        ids = {h: sid("user", h) for h in emails}
        pairs = [{"user_id": a, "friend_id": b, "source": "contacts"} for a in ids.values() for b in ids.values() if a != b]
        if pairs:
            s.execute(insert(Friend).values(pairs).on_conflict_do_nothing(index_elements=["user_id", "friend_id"]))
    return result


def problems(emails: dict[str, str]) -> list[str]:
    """What is wrong with the email list (empty = fine to run)."""
    out = [f"{h} has no email in seed/accounts.local.json" for h in LOGIN_HANDLES if h not in emails]
    out += [f"{h}: '{e}' is not an email address" for h, e in emails.items() if not EMAIL.match(e)]
    out += [f"{h}: {e} is a placeholder, not a real address" for h, e in emails.items() if e.lower().endswith("@example.com")]
    seen: dict[str, str] = {}
    for h, e in emails.items():
        if e.lower() in seen:
            out.append(f"{h} and {seen[e.lower()]} have the same email")
        seen[e.lower()] = h
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="show the database and the accounts, change nothing")
    args = parser.parse_args()
    load_env()                                      # DATABASE_URL already in the shell wins over .env

    url = make_url(get_database_url())
    emails = {h: e for h, e in load_emails().items() if h in LOGIN_HANDLES}
    bad = problems(emails)
    if bad:
        print("Cannot continue:\n  " + "\n  ".join(bad))
        return 1
    print(f"Database: {url.host}:{url.port}/{url.database}")
    for handle in LOGIN_HANDLES:
        print(f"  {handle:<8} {emails[handle]}")
    if args.dry_run:
        print("Dry run: nothing changed.")
        return 0

    if input(f"Type the database name ({url.database}) to create these accounts there: ").strip() != url.database:
        print("Cancelled")
        return 1
    password = getpass.getpass("Password everyone will sign in with: ")
    if getpass.getpass("Again: ") != password:
        print("The two passwords differ. Nothing changed.")
        return 1
    try:
        done = create_accounts(emails, password)
    except ValueError as e:
        print(e)
        return 1
    for handle, what in done.items():
        print(f"  {handle:<8} {what}")
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
