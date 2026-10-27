"""Print each test user's webhook URL, to paste into that user's Muse webhook setting.

    python -m scripts.muse_show_urls https://abcd-1234.ngrok-free.app

The URLs contain each user's secret token. Share each one only with its user.
"""

import sys

from app.sources.muse.settings import INTERNAL_USERS, load_or_create_tokens, load_settings


def main(argv: list[str]) -> int:
    base = (argv[0] if argv else "http://127.0.0.1:8097").rstrip("/")
    tokens = load_or_create_tokens(load_settings().tokens_path)
    for user_id, name in INTERNAL_USERS.items():
        print(f"{user_id} ({name}): {base}/v1/inbox/{tokens[user_id]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
