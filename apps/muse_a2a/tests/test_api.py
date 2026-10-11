import json
from dataclasses import replace

import pytest

from app import mock_muse


USER = "user_001"
MUSE = "muse-alberto"


def connect_body(token: str, user_id: str = USER, muse_agent_id: str = MUSE) -> dict:
    return {"user_id_in_platform": user_id, "muse_agent_id": muse_agent_id, "pact_grant_token": token}


def test_manifest_is_public_and_describes_the_agent(client):
    response = client.get("/.well-known/pap-manifest.json")
    assert response.status_code == 200
    manifest = response.json()
    assert manifest["agent"]["name"] == "Social Event Indexer Agent"
    assert manifest["supported_protocols"] == ["PACT-1.0"]
    assert manifest["capabilities"]["required_scopes"] == ["social_feed:read"]
    assert "social_feed:read" in manifest["capabilities"]["scopes"]
    assert manifest["endpoints"]["connect"] == {
        "method": "POST",
        "url": "http://127.0.0.1:8095/v1/a2a/connect",
        "content_type": "application/json",
    }


def test_connect_saves_connection_but_not_the_token(client, settings):
    token = mock_muse.mint_mock_grant(settings, MUSE)
    response = client.post("/v1/a2a/connect", json=connect_body(token))

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "connected"
    assert body["muse_agent_id"] == MUSE
    assert body["scopes"] == ["social_feed:read"]

    raw = settings.store_path.read_text(encoding="utf-8")
    saved = json.loads(raw)["users"][USER]["connection"]
    assert saved["muse_agent_id"] == MUSE
    assert saved["grant_id"] == body["grant_id"]
    assert token not in raw
    assert json.loads(raw)["audit_log"][-1]["outcome"] == "connected"


@pytest.mark.parametrize(
    ("grant_kwargs", "presented_muse_id", "status", "code"),
    [
        ({"ttl_seconds": -120}, MUSE, 401, "grant_expired"),
        ({"issuer": "https://untrusted.example"}, MUSE, 401, "untrusted_issuer"),
        ({"audience": "some-other-agent"}, MUSE, 401, "invalid_audience"),
        ({"scopes": ["profile:read"]}, MUSE, 403, "insufficient_scope"),
        ({}, "muse-someone-else", 403, "grant_subject_mismatch"),
    ],
)
def test_connect_rejects_bad_grants(client, settings, grant_kwargs, presented_muse_id, status, code):
    token = mock_muse.mint_mock_grant(settings, MUSE, **grant_kwargs)
    response = client.post("/v1/a2a/connect", json=connect_body(token, muse_agent_id=presented_muse_id))

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert client.get("/v1/debug/state").json()["users"][0]["connection"] is None
    rejected = client.get("/v1/debug/audit", params={"user_id": USER}).json()[-1]
    assert rejected["outcome"] == "rejected"
    assert rejected["error"]["code"] == code


@pytest.mark.parametrize(
    "token_for",
    [
        lambda settings: mock_muse.mint_mock_grant(replace(settings, mock_pact_signing_key="x" * 40), MUSE),
        lambda settings: "not-a-jwt",
    ],
    ids=["wrong-signing-key", "malformed"],
)
def test_connect_rejects_unverifiable_tokens(client, settings, token_for):
    response = client.post("/v1/a2a/connect", json=connect_body(token_for(settings)))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_grant"


def test_connect_rejects_unknown_users_and_unsafe_agent_ids(client, settings):
    token = mock_muse.mint_mock_grant(settings, MUSE)
    unknown = client.post("/v1/a2a/connect", json=connect_body(token, user_id="user_999"))
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "unknown_user"

    unsafe = client.post("/v1/a2a/connect", json=connect_body(token, muse_agent_id="evil.example/x?"))
    assert unsafe.status_code == 422


def test_one_muse_agent_cannot_link_to_two_users(client, settings):
    first = client.post("/v1/a2a/connect", json=connect_body(mock_muse.mint_mock_grant(settings, MUSE)))
    assert first.status_code == 200

    second = client.post(
        "/v1/a2a/connect",
        json=connect_body(mock_muse.mint_mock_grant(settings, MUSE), user_id="user_002"),
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "muse_agent_already_linked"


def test_debug_mock_grant_can_be_used_to_connect(client):
    minted = client.post("/v1/debug/mock-grant", json={"muse_agent_id": MUSE})
    assert minted.status_code == 200
    response = client.post("/v1/a2a/connect", json=connect_body(minted.json()["pact_grant_token"]))
    assert response.status_code == 200


def test_trigger_route_runs_the_full_flow(client, settings, store):
    client.post("/v1/a2a/connect", json=connect_body(mock_muse.mint_mock_grant(settings, MUSE)))

    response = client.post(f"/v1/debug/users/{USER}/social-events")

    assert response.status_code == 200
    result = response.json()
    assert result["event_count"] == len(result["events"]) > 0
    assert {event["category"] for event in result["events"]} <= {"tech", "ai", "music"}
    assert result["receipt_claims"]["transactionId"] == result["transaction_id"]

    entry = store.audit_log(user_id=USER)[-1]
    assert entry["audit_id"] == result["audit_id"]
    assert entry["outcome"] == "completed"
    assert entry["signed_receipt"] == result["signed_receipt"]


def test_trigger_route_requires_a_connection(client):
    response = client.post(f"/v1/debug/users/{USER}/social-events")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "not_connected"
