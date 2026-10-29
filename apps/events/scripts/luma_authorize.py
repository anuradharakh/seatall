"""Sign in to Luma once as the SeatAll Luma account and save the sign-in (EV2).

    python -m scripts.luma_authorize                # opens the Luma sign-in in your browser
    python -m scripts.luma_authorize --no-browser   # prints the link: paste it into a private window
    python -m scripts.luma_authorize --status       # is a sign-in saved? (never prints the token)
    python -m scripts.luma_authorize --sign-out     # delete the saved sign-in

Luma gives the token to whichever account the browser is signed in to: make sure that's
the SeatAll account, not a personal one. After signing in, this prints the account's name.
The token is saved under LUMA_TOKEN_DIR (default apps/luma_events/.luma_tokens, git-ignored)
and can act as that account: never commit or share it.
"""

import argparse
import asyncio
from datetime import datetime

from app.sources.luma import settings as config
from app.sources.luma.client import account_name, call, connect, sign_out, token_info


def _print_status(info: dict) -> None:
    if not info["signed_in"]:
        print("Luma: not signed in.")
        return
    expires = info["access_expires_at"]
    when = datetime.fromtimestamp(expires).strftime("%Y-%m-%d %H:%M") if expires else "unknown"
    print(f"Luma: signed in. Refresh token: {'yes' if info['has_refresh_token'] else 'no'}; "
          f"access renews after {when} (local time).")


async def authorize(open_browser: bool) -> None:
    await sign_out()    # always start fresh, so a wrong account can't linger
    print("Sign in to Luma as the SeatAll account, then click Authorize.")
    async with connect(interactive=True, open_browser=open_browser) as (client, _):
        me = await call(client, "get_self")
        name = None if me.is_error else account_name(me)
    print(f"Signed in to Luma as: {name or '(name not available)'}")
    print("If that isn't the SeatAll account, run --sign-out and sign in again in a private window.")
    _print_status(await token_info())
    print("Saved to Secret Manager secret LUMA_OAUTH" if config.token_store_kind() == "gcp" else f"Saved under {config.token_dir()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--no-browser", action="store_true", help="Print the sign-in link instead of opening it")
    group.add_argument("--status", action="store_true", help="Show whether a sign-in is saved")
    group.add_argument("--sign-out", action="store_true", help="Delete the saved sign-in")
    args = parser.parse_args()
    if args.status:
        _print_status(asyncio.run(token_info()))
    elif args.sign_out:
        asyncio.run(sign_out())
        print("Luma: signed out (saved sign-in deleted).")
    else:
        asyncio.run(authorize(open_browser=not args.no_browser))


if __name__ == "__main__":
    main()
