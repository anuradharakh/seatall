import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app import mock_muse
from app.keys import key_id


USER = "user_001"


def send(client, settings, body=None, token=None, user_id=USER):
    token = token or mock_muse.sign_pa_jwt(settings, mock_muse.sub_for(settings, user_id))
    body = body or mock_muse.send_request("AI Builders Night at West Loop Innovation Hub, Thu Oct 15, 6:30 PM")
    return client.post("/a2a/message:send", json=body, headers={"Authorization": f"Bearer {token}"})


def test_agent_card_has_pact_required_fields(client, settings):
    card = client.get("/.well-known/agent-card.json").json()
    assert card["supportedInterfaces"] == [
        {"url": "http://127.0.0.1:8096/a2a", "protocolBinding": "HTTP+JSON", "protocolVersion": "1.0"}
    ]
    assert card["securitySchemes"]["paJwt"]["httpAuthSecurityScheme"] == {"scheme": "Bearer", "bearerFormat": "JWT"}
    assert card["securityRequirements"] == [{"schemes": {"paJwt": {"list": []}}}]
    assert card["defaultInputModes"] == ["text/plain"]
    assert card["capabilities"] == {"streaming": False, "pushNotifications": False, "extendedAgentCard": False}
    assert [skill["id"] for skill in card["skills"]] == ["share_events"]
    for field in ("name", "provider", "version", "defaultOutputModes"):
        assert field in card


def test_accepts_events_and_returns_a_verifiable_receipt(client, settings, runtime):
    response = send(client, settings)

    assert response.status_code == 200
    message = response.json()["message"]
    assert message["role"] == "ROLE_AGENT"
    assert "Saved 1 event to Alberto's SeatAll inbox" in message["parts"][0]["text"]

    receipt = message["metadata"]["pact.receipt"]
    jwks = client.get("/.well-known/jwks.json").json()
    public_key = jwt.PyJWKSet.from_dict(jwks).keys[0].key
    signed = jwt.decode(receipt["jws"], public_key, algorithms=["ES256"])
    assert signed == receipt["claims"]
    assert set(signed) == {"grantId", "user", "pa", "brand", "scopesUsed", "actions", "ts"}
    assert signed["grantId"] is None
    assert signed["user"] == USER
    assert signed["pa"] == "https://mock-muse.invalid"
    assert signed["brand"] == settings.interface_url
    assert signed["actions"][0]["tool"] == "save_shared_events"

    [event] = runtime.store.events_for(USER)
    assert event["title"] == "AI Builders Night"
    entry = runtime.store.audit_log(user_id=USER)[-1]
    assert entry["outcome"] == "accepted"
    assert entry["text"].startswith("AI Builders Night")  # original text kept for audit
    assert entry["event_ids"] == [event["event_id"]]


@pytest.mark.parametrize(
    "make_token",
    [
        lambda s: mock_muse.sign_pa_jwt(
            s, mock_muse.sub_for(s, USER), key=ec.generate_private_key(ec.SECP256R1()),
            kid=key_id(mock_muse.mock_muse_key(s))),
        lambda s: mock_muse.sign_pa_jwt(s, mock_muse.sub_for(s, USER), audience="https://other.example/a2a"),
        lambda s: mock_muse.sign_pa_jwt(s, mock_muse.sub_for(s, USER), issued_at=int(time.time()) - 600),
        lambda s: mock_muse.sign_pa_jwt(s, mock_muse.sub_for(s, USER), lifetime=301),
        lambda s: mock_muse.sign_pa_jwt(s, mock_muse.sub_for(s, USER), issued_at=int(time.time()) + 120),
        lambda s: jwt.encode({"iss": "https://mock-muse.invalid", "sub": "x"}, "secret" * 6, algorithm="HS256"),
        lambda s: "not-a-jwt",
    ],
    ids=["bad-signature", "wrong-audience", "expired", "lifetime-over-300s", "iat-in-future", "hs256", "malformed"],
)
def test_rejects_bad_personal_agent_jwts(client, settings, runtime, make_token):
    response = send(client, settings, token=make_token(settings))

    assert response.status_code == 401
    assert response.json()["error"]["status"] == "UNAUTHENTICATED"
    assert runtime.store.events_for(USER) == []
    assert runtime.store.audit_log()[-1]["outcome"] == "rejected"


def test_rejects_missing_token(client):
    response = client.post("/a2a/message:send", json=mock_muse.send_request("hi"))
    assert response.status_code == 401


def test_rejects_unknown_user(client, settings, runtime):
    response = send(client, settings, token=mock_muse.sign_pa_jwt(settings, "mu_not_linked_000"))

    assert response.status_code == 403
    assert response.json()["error"]["status"] == "PERMISSION_DENIED"
    entry = runtime.store.audit_log()[-1]
    assert entry["outcome"] == "rejected"
    assert entry.get("user_id") is None


@pytest.mark.parametrize(
    ("message", "status", "reason"),
    [
        ({"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"events": []}}]}, 400, "CONTENT_TYPE_NOT_SUPPORTED"),
        ({"messageId": "m1", "role": "ROLE_USER", "parts": [{"text": "x", "mediaType": "image/png"}]}, 400, "CONTENT_TYPE_NOT_SUPPORTED"),
        ({"messageId": "m1", "role": "ROLE_AGENT", "parts": [{"text": "hi"}]}, 400, "INVALID_PARAMS"),
        ({"messageId": "m1", "role": "ROLE_USER", "parts": [{"text": "   "}]}, 400, "INVALID_PARAMS"),
        ({"role": "ROLE_USER", "parts": [{"text": "hi"}]}, 400, "INVALID_PARAMS"),
        ({"messageId": "m1", "role": "ROLE_USER", "parts": []}, 400, "INVALID_PARAMS"),
        ({"messageId": "m1", "role": "ROLE_USER", "contextId": "nope", "parts": [{"text": "hi"}]}, 400, "INVALID_PARAMS"),
        ({"messageId": "m1", "role": "ROLE_USER", "taskId": "t1", "parts": [{"text": "hi"}]}, 404, "TASK_NOT_FOUND"),
    ],
    ids=["non-text-part", "non-text-media-type", "wrong-role", "blank-text", "no-message-id",
         "no-parts", "unknown-context", "task-id"],
)
def test_rejects_invalid_messages_with_pact_errors(client, settings, runtime, message, status, reason):
    response = send(client, settings, body={"message": message})

    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == status
    assert error["details"] == [
        {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason, "domain": "a2a-protocol.org"}
    ]
    assert runtime.store.audit_log()[-1]["outcome"] == "rejected"


def test_repeated_message_id_returns_the_original_reply(client, settings, runtime):
    body = mock_muse.send_request("Jazz night at Green Mill, Oct 16, 9 PM", message_id="m-fixed")
    first = send(client, settings, body=body)
    second = send(client, settings, body=body)

    assert second.json() == first.json()
    assert len(runtime.store.events_for(USER)) == 1
    assert runtime.store.audit_log()[-1]["outcome"] == "replayed"


def test_same_event_in_a_new_message_is_skipped_as_duplicate(client, settings, runtime):
    send(client, settings)
    response = send(client, settings)  # same text, new messageId

    assert "Already saved, skipped: AI Builders Night" in response.json()["message"]["parts"][0]["text"]
    assert len(runtime.store.events_for(USER)) == 1


def test_context_id_from_a_reply_can_be_reused(client, settings):
    context_id = send(client, settings).json()["message"]["contextId"]
    body = mock_muse.send_request("DJ set at Smartbar, Oct 17, 11 PM")
    body["message"]["contextId"] = context_id
    response = send(client, settings, body=body)
    assert response.status_code == 200
    assert response.json()["message"]["contextId"] == context_id


def test_task_operations(client):
    assert client.get("/a2a/tasks").json() == {"tasks": [], "nextPageToken": "", "pageSize": 50, "totalSize": 0}
    assert client.get("/a2a/tasks", params={"pageSize": 101}).status_code == 400
    assert client.get("/a2a/tasks/t1").json()["error"]["details"][0]["reason"] == "TASK_NOT_FOUND"
    assert client.post("/a2a/tasks/t1:cancel").status_code == 404
