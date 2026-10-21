"""PACT §5.6 receipts, signed by us (the provider) with our ES256 key.

Our public key is served at /.well-known/jwks.json. PACT expects receipt keys
at the ``jwks_uri`` of the provider's RFC 8414 metadata; this POC has no
authorization server (no delegation, see README), so it serves the JWKS
directly instead.
"""

import hashlib
from datetime import datetime, timezone
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import ec


def args_hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def sign_receipt(
    *,
    private_key: ec.EllipticCurvePrivateKey,
    kid: str,
    user_id: str,
    pa: str,
    brand: str,
    actions: list[dict[str, Any]],
    grant_id: str | None = None,
    scopes_used: list[str] | None = None,
) -> dict[str, Any]:
    """Return ``{"jws": ..., "claims": ...}``, where ``jws`` is the compact JWS of ``claims``.

    ``grantId`` is null and ``scopesUsed`` is empty because these calls are not
    made under a delegation token.
    """
    claims = {
        "grantId": grant_id,
        "user": user_id,
        "pa": pa,
        "brand": brand,
        "scopesUsed": scopes_used or [],
        "actions": actions,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    jws = jwt.encode(claims, private_key, algorithm="ES256", headers={"kid": kid})
    return {"jws": jws, "claims": claims}
