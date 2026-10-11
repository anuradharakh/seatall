"""Trigger a Muse social-event request from the command line (Step 4).

    python trigger.py user_001
    python trigger.py user_002 --muse-agent-id muse-beste

Runs in-process against the shared JSON store, so the API server does not need
to be running. If the user has no active connection (or --muse-agent-id is
given), the script first pairs them with a mock PACT grant, going through the
same verification as POST /v1/a2a/connect. The result is printed to stdout as
JSON; progress messages go to stderr.
"""

import argparse
import asyncio
import json
import sys

from app import mock_muse
from app.config import get_settings
from app.connections import connect_muse_agent, require_active_connection
from app.errors import A2AError
from app.muse_client import request_social_events_from_muse
from app.schemas import ConnectRequest
from app.store import get_store


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    store = get_store()

    parser = argparse.ArgumentParser(description="Request social events from a user's Muse agent.")
    parser.add_argument("user_id", choices=[user.user_id for user in settings.internal_users])
    parser.add_argument(
        "--muse-agent-id",
        help="pair the user with this Muse agent first (default when not connected: muse-<user_id>)",
    )
    args = parser.parse_args(argv)

    try:
        if args.muse_agent_id or not _has_active_connection(store, args.user_id):
            if settings.pact_jwks_url:
                print(
                    "Not connected, and mock grants are disabled because PACT_JWKS_URL is set. "
                    "Connect through POST /v1/a2a/connect first.",
                    file=sys.stderr,
                )
                return 1
            muse_agent_id = args.muse_agent_id or f"muse-{args.user_id}"
            connection = connect_muse_agent(
                ConnectRequest(
                    user_id_in_platform=args.user_id,
                    muse_agent_id=muse_agent_id,
                    pact_grant_token=mock_muse.mint_mock_grant(settings, muse_agent_id),
                ),
                store=store,
                settings=settings,
            )
            print(f"Paired {args.user_id} with {muse_agent_id} (grant {connection.grant_id}).", file=sys.stderr)

        result = asyncio.run(request_social_events_from_muse(args.user_id, store=store, settings=settings))
    except A2AError as exc:
        print(f"Failed [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1

    print(json.dumps(result.model_dump(mode="json"), indent=2))
    print(
        f"{result.event_count} events, transaction {result.transaction_id}. "
        f"Audit entry {result.audit_id} saved to {store.path}",
        file=sys.stderr,
    )
    return 0


def _has_active_connection(store, user_id: str) -> bool:
    try:
        require_active_connection(store, user_id)
    except A2AError:
        return False
    return True


if __name__ == "__main__":
    sys.exit(main())
