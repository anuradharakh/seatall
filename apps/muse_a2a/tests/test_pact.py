import json
import time
from dataclasses import replace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app import mock_muse, pact
from app.errors import A2AError


def test_result_hash_ignores_key_order():
    assert pact.result_hash([{"a": 1, "b": 2}]) == pact.result_hash([{"b": 2, "a": 1}])
    assert pact.result_hash([{"a": 1}]) != pact.result_hash([{"a": 2}])


def test_jwks_mode_verifies_es256_grants_and_rejects_mock_ones(settings, monkeypatch):
    """Exercises the production path: Meta-style JWKS with an ES256 key."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key()))
    jwk.update(kid="test-key", alg="ES256", use="sig")
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [jwk]})
    jwks_settings = replace(settings, pact_jwks_url="https://jwks.test.invalid/keys.json")

    now = int(time.time())
    claims = {
        "iss": settings.muse_issuer,
        "sub": "muse-anu",
        "aud": settings.agent_id,
        "iat": now,
        "exp": now + 600,
        "scope": "social_feed:read",
        "grant_id": "grant_jwks",
    }
    token = jwt.encode(claims, private_key, algorithm="ES256", headers={"kid": "test-key"})

    grant = pact.verify_grant_token(token, settings=jwks_settings, muse_agent_id="muse-anu")
    assert grant.grant_id == "grant_jwks"

    with pytest.raises(A2AError) as info:
        pact.verify_grant_token(
            mock_muse.mint_mock_grant(settings, "muse-anu"),
            settings=jwks_settings,
            muse_agent_id="muse-anu",
        )
    assert info.value.code == "invalid_grant"
