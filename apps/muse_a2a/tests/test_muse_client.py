import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest

from app import mock_muse
from app.connections import connect_muse_agent
from app.errors import A2AError
from app.muse_client import request_social_events_from_muse
from app.schemas import ConnectRequest, MuseConnection


USER = "user_002"
MUSE = "muse-beste"


@pytest.fixture
def connected(store, settings):
    token = mock_muse.mint_mock_grant(settings, MUSE)
    connect_muse_agent(
        ConnectRequest(user_id_in_platform=USER, muse_agent_id=MUSE, pact_grant_token=token),
        store=store,
        settings=settings,
    )


def run(store, settings, handler):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await request_social_events_from_muse(USER, store=store, settings=settings, http_client=client)

    return asyncio.run(go())


def test_sends_a_pact_a2a_request_and_records_the_receipt(store, settings, connected):
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return mock_muse.handle_gateway_request(request, settings)

    result = run(store, settings, handler)

    request = seen[0]
    assert str(request.url) == f"https://meta.ai/{MUSE}/a2a-gateway"
    message = json.loads(request.content)["message"]
    assert uuid.UUID(result.transaction_id).version == 4
    assert message["messageId"] == result.transaction_id
    assert message["metadata"]["seatall.transactionId"] == result.transaction_id
    assert message["role"] == "ROLE_USER"
    assert "tech, AI, or music events" in message["parts"][0]["text"]

    token = request.headers["Authorization"].removeprefix("Bearer ")
    claims = jwt.decode(token, settings.agent_signing_key, algorithms=["HS256"], audience=settings.muse_issuer)
    assert claims["jti"] == result.transaction_id
    assert claims["sub"] == MUSE
    assert claims["exp"] - claims["iat"] <= 300

    assert result.events
    assert result.receipt_claims["transactionId"] == result.transaction_id
    entry = store.audit_log(user_id=USER)[-1]
    assert entry["outcome"] == "completed"
    assert entry["transaction_id"] == result.transaction_id
    assert entry["signed_receipt"] == result.signed_receipt
    assert len(entry["events"]) == result.event_count


def tamper_with_events(settings):
    def handler(request):
        body = mock_muse.handle_gateway_request(request, settings).json()
        body["message"]["parts"][1]["data"]["events"][0]["title"] = "Injected event"
        return httpx.Response(200, json=body)

    return handler


def forge_receipt_signature(settings):
    def handler(request):
        body = mock_muse.handle_gateway_request(request, settings).json()
        receipt = body["message"]["metadata"]["pact.receipt"]
        receipt["jws"] = jwt.encode(receipt["claims"], "attacker-key-" * 4, algorithm="HS256")
        return httpx.Response(200, json=body)

    return handler


@pytest.mark.parametrize("make_handler", [tamper_with_events, forge_receipt_signature])
def test_rejects_data_whose_receipt_does_not_verify(store, settings, connected, make_handler):
    with pytest.raises(A2AError) as info:
        run(store, settings, make_handler(settings))

    assert info.value.code == "invalid_receipt"
    entry = store.audit_log(user_id=USER)[-1]
    assert entry["outcome"] == "failed"
    assert entry["error"]["code"] == "invalid_receipt"
    assert "events" not in entry


def test_logs_gateway_errors(store, settings, connected):
    with pytest.raises(A2AError) as info:
        run(store, settings, lambda request: httpx.Response(500, json={"error": "boom"}))

    assert info.value.code == "muse_error"
    entry = store.audit_log(user_id=USER)[-1]
    assert entry["outcome"] == "failed"
    assert entry["response_status"] == 500


def test_logs_unreachable_gateways(store, settings, connected):
    def handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(A2AError) as info:
        run(store, settings, handler)

    assert info.value.code == "muse_unreachable"
    assert store.audit_log(user_id=USER)[-1]["response_status"] is None


def test_refuses_to_call_muse_once_the_grant_has_expired(store, settings):
    now = datetime.now(timezone.utc)
    store.save_connection(
        USER,
        MuseConnection(
            muse_agent_id=MUSE,
            scopes=["social_feed:read"],
            grant_id="mockgrant_old",
            issuer=settings.muse_issuer,
            grant_expires_at=now - timedelta(minutes=1),
            connected_at=now - timedelta(days=8),
        ),
    )

    def handler(request):
        raise AssertionError("Muse should not be called with an expired grant")

    with pytest.raises(A2AError) as info:
        run(store, settings, handler)
    assert info.value.code == "grant_expired"


def test_default_client_uses_the_simulated_gateway(store, settings, connected):
    result = asyncio.run(request_social_events_from_muse(USER, store=store, settings=settings))
    assert result.muse_agent_id == MUSE
    assert result.event_count > 0
