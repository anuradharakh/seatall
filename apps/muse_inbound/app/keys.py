"""ES256 keys and JWKS resolution.

``JwksKeyResolver`` finds the key named by a token's ``kid`` in a JWK set. The
set comes from a fetch function, so the same resolver works for a real
``https`` jwks_uri and for the local mock (a ``file:`` URI under data/keys).
"""

import hashlib
import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


JwksFetcher = Callable[[], dict[str, Any]]


def load_or_create_es256_key(path: Path) -> ec.EllipticCurvePrivateKey:
    """Load a PEM private key, generating and saving one on first use (dev only)."""
    if path.exists():
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey):
            raise ValueError(f"{path} is not an EC private key.")
        return key
    key = ec.generate_private_key(ec.SECP256R1())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return key


def key_id(private_key: ec.EllipticCurvePrivateKey) -> str:
    der = private_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return hashlib.sha256(der).hexdigest()[:16]


def public_jwks(private_key: ec.EllipticCurvePrivateKey) -> dict[str, Any]:
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key()))
    jwk.update(kid=key_id(private_key), alg="ES256", use="sig")
    return {"keys": [jwk]}


def fetcher_for(jwks_uri: str) -> JwksFetcher:
    """Fetch a JWK set from an ``https`` URL, or from a ``file:`` URI for the mock."""
    parsed = urlparse(jwks_uri)
    if parsed.scheme == "file":
        path = Path(url2pathname(unquote(parsed.path)))
        return lambda: json.loads(path.read_text(encoding="utf-8"))
    if parsed.scheme == "https":
        def fetch() -> dict[str, Any]:
            response = httpx.get(jwks_uri, timeout=5.0, follow_redirects=False)
            response.raise_for_status()
            return response.json()
        return fetch
    raise ValueError(f"jwks_uri must be https (or file: for the mock), not {jwks_uri!r}.")


class JwksKeyResolver:
    def __init__(self, fetch: JwksFetcher):
        self._fetch = fetch
        self._keys: dict[str, Any] | None = None
        self._lock = threading.Lock()

    def key_for(self, token: str) -> Any:
        """The verification key for ``token``. Refetches once on an unknown ``kid``."""
        kid = jwt.get_unverified_header(token).get("kid")
        key = self._lookup(kid, refresh=False)
        if key is None:
            key = self._lookup(kid, refresh=True)  # the agent may have rotated keys
        if key is None:
            raise jwt.InvalidKeyError(f"No key in the personal agent's JWKS matches kid {kid!r}.")
        return key

    def _lookup(self, kid: str | None, *, refresh: bool) -> Any:
        with self._lock:
            if self._keys is None or refresh:
                jwks = jwt.PyJWKSet.from_dict(self._fetch())
                self._keys = {jwk.key_id: jwk.key for jwk in jwks.keys}
            if kid is None and len(self._keys) == 1:
                return next(iter(self._keys.values()))
            return self._keys.get(kid)
