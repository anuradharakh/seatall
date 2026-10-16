from __future__ import annotations

from typing import Any

import jwt
from jwt import PyJWKClient

from seatall_mcp.config import Settings
from seatall_mcp.models.schemas import CurrentIdentity


class InvalidAccessToken(RuntimeError):
    pass


class JwtIdentityVerifier:
    """Validate an OAuth/OIDC access token and map its claims to a SeatAll identity."""

    def __init__(self, settings: Settings):
        self.settings = settings
        if not settings.jwt_jwks_url:
            raise ValueError("JWT_JWKS_URL is required")
        self.jwks_client = PyJWKClient(settings.jwt_jwks_url, cache_keys=True)

    def verify(self, token: str) -> CurrentIdentity:
        try:
            signing_key = self.jwks_client.get_signing_key_from_jwt(token)
            claims: dict[str, Any] = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256", "RS384", "RS512", "ES256", "ES384", "ES512"],
                audience=self.settings.jwt_audience,
                issuer=self.settings.jwt_issuer,
                options={"require": ["exp", "iat", "sub"]},
            )
        except Exception as exc:  # PyJWT exposes several provider-specific subclasses
            raise InvalidAccessToken("The access token is invalid or expired") from exc

        email = self._extract_email(claims)
        token_scopes = self._extract_scopes(claims)
        required = set(self.settings.jwt_required_scopes)
        if required and not required.issubset(token_scopes):
            missing = sorted(required - token_scopes)
            raise InvalidAccessToken(f"Missing required scopes: {', '.join(missing)}")

        return CurrentIdentity(
            subject=str(claims["sub"]),
            email=email,
            display_name=claims.get("name"),
            scopes=frozenset(token_scopes),
        )

    def _extract_email(self, claims: dict[str, Any]) -> str:
        for claim_name in self.settings.jwt_email_claims:
            value = claims.get(claim_name)
            if isinstance(value, str) and "@" in value:
                return value.lower().strip()
        raise InvalidAccessToken("The access token does not contain a usable email claim")

    @staticmethod
    def _extract_scopes(claims: dict[str, Any]) -> set[str]:
        scope = claims.get("scope", "")
        scopes = set(scope.split()) if isinstance(scope, str) else set()
        scp = claims.get("scp")
        if isinstance(scp, str):
            scopes.update(scp.split())
        elif isinstance(scp, list):
            scopes.update(str(item) for item in scp)
        permissions = claims.get("permissions")
        if isinstance(permissions, list):
            scopes.update(str(item) for item in permissions)
        return scopes
