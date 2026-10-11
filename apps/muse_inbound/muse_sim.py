"""Play Meta Muse: sign a personal-agent JWT and share events with SeatAll as text.

    python muse_sim.py user_001                    # tidy message, in-process
    python muse_sim.py user_002 --message messy
    python muse_sim.py user_003 --text "DJ set at Smartbar sat 11pm"
    python muse_sim.py user_001 --tamper expired   # see a rejection
    python muse_sim.py user_001 --server http://127.0.0.1:8096

By default the request goes to the app in-process (no server, no network).
With --server it goes to a running server, which must use the same data/keys
folder so it trusts the mock Muse key.
"""

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from cryptography.hazmat.primitives.asymmetric import ec

from app import mock_muse
from app.config import load_settings
from app.keys import key_id


TAMPERS = ("bad-signature", "wrong-audience", "expired", "non-text", "unlinked-user")


def build_call(settings, user_id: str, kind: str, text: str | None, tamper: str | None) -> tuple[str, dict]:
    name = next(u.display_name for u in settings.internal_users if u.user_id == user_id)
    today = datetime.now(ZoneInfo(settings.timezone)).date()
    body = mock_muse.send_request(text or mock_muse.SAMPLE_MESSAGES[kind](name, today))
    sub = mock_muse.sub_for(settings, user_id)

    if tamper == "bad-signature":
        # Claims the real Muse kid, but is signed by a key Muse never published.
        token = mock_muse.sign_pa_jwt(
            settings, sub, key=ec.generate_private_key(ec.SECP256R1()),
            kid=key_id(mock_muse.mock_muse_key(settings)),
        )
    elif tamper == "wrong-audience":
        token = mock_muse.sign_pa_jwt(settings, sub, audience="https://some-other-business.example/a2a")
    elif tamper == "expired":
        token = mock_muse.sign_pa_jwt(settings, sub, issued_at=int(time.time()) - 600)
    elif tamper == "unlinked-user":
        token = mock_muse.sign_pa_jwt(settings, "mu_not_linked_000")
    else:
        token = mock_muse.sign_pa_jwt(settings, sub)
    if tamper == "non-text":
        body = mock_muse.send_request(parts=[{"data": {"events": []}, "mediaType": "application/json"}])
    return token, body


async def send(server: str | None, token: str, body: dict) -> httpx.Response:
    if server:
        transport, base = None, server.rstrip("/")
    else:
        from main import app

        transport, base = httpx.ASGITransport(app=app), "http://muse-inbound.local"
    async with httpx.AsyncClient(transport=transport, base_url=base, timeout=60) as client:
        return await client.post("/a2a/message:send", json=body, headers={"Authorization": f"Bearer {token}"})


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description="Simulate Meta Muse sharing events with SeatAll.")
    parser.add_argument("user_id", choices=[u.user_id for u in settings.internal_users])
    parser.add_argument("--message", choices=sorted(mock_muse.SAMPLE_MESSAGES), default="tidy")
    parser.add_argument("--text", help="send this text instead of a sample message")
    parser.add_argument("--tamper", choices=TAMPERS, help="send a request that should be rejected")
    parser.add_argument("--server", help="base URL of a running server (default: in-process)")
    args = parser.parse_args(argv)

    token, body = build_call(settings, args.user_id, args.message, args.text, args.tamper)
    print("Muse says:\n" + "\n".join(p.get("text", json.dumps(p)) for p in body["message"]["parts"]) + "\n",
          file=sys.stderr)
    response = asyncio.run(send(args.server, token, body))
    print(f"HTTP {response.status_code}", file=sys.stderr)
    reply = response.json()
    if response.is_success:
        print("SeatAll replies:\n" + reply["message"]["parts"][0]["text"] + "\n", file=sys.stderr)
    print(json.dumps(reply, indent=2))
    return 0 if response.is_success else 1


if __name__ == "__main__":
    sys.exit(main())
