"""Issue the webhook URL of each test user, to paste into that user's Muse webhook setting.

    python -m scripts.muse_show_urls https://abcd-1234.ngrok-free.app            # issue for users who have no token yet
    python -m scripts.muse_show_urls https://... --rotate user_002               # new token for one user (the old URL stops working)
    python -m scripts.muse_show_urls --revoke user_002                           # switch a user's URL off
    python -m scripts.muse_show_urls --status                                    # who has a token

Tokens are kept in the database as hashes, so a URL is visible only once, when it is issued: copy it then. A token from the
old local file (apps/events/data/tokens.json) is imported on the first run, so a URL already pasted into Muse keeps working
(its URL is not shown again).
"""

import argparse
import json
import sys
from pathlib import Path

from app.db import get_engine
from app.sources.muse import store
from app.sources.muse.settings import INTERNAL_USERS

OLD_FILE = Path(__file__).resolve().parent.parent / "data" / "tokens.json"


def _import_old_file(engine) -> list[str]:
    if not OLD_FILE.exists():
        return []
    have, imported = store.users_with_tokens(engine), []
    for user_id, token in json.loads(OLD_FILE.read_text(encoding="utf-8")).items():
        if user_id in INTERNAL_USERS and user_id not in have:
            store.import_token(engine, user_id, token)
            imported.append(user_id)
    return imported


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base", nargs="?", default="http://127.0.0.1:8097", help="public base URL of the webhook")
    parser.add_argument("--rotate", metavar="USER", help="issue a new token for this user")
    parser.add_argument("--revoke", metavar="USER", help="delete this user's token")
    parser.add_argument("--status", action="store_true", help="list who has a token (never prints one)")
    args = parser.parse_args(argv)
    engine, base = get_engine(), args.base.rstrip("/")
    for user in (args.rotate, args.revoke):
        if user and user not in INTERNAL_USERS:
            parser.error(f"unknown user {user!r}: one of {', '.join(INTERNAL_USERS)}")
    if args.revoke:
        print("revoked" if store.revoke_token(engine, args.revoke) else "that user had no token")
        return 0
    imported = _import_old_file(engine)
    if imported:
        print(f"Imported from {OLD_FILE.name}: {', '.join(imported)} (their existing URLs keep working; not shown again)")
    if args.status:
        have = store.users_with_tokens(engine)
        for user_id, name in INTERNAL_USERS.items():
            print(f"{user_id} ({name}): {'has a token' if user_id in have else 'no token'}")
        return 0
    have = store.users_with_tokens(engine)
    for user_id, name in INTERNAL_USERS.items():
        if user_id == args.rotate or user_id not in have:
            print(f"{user_id} ({name}): {base}/v1/inbox/{store.issue_token(engine, user_id)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
