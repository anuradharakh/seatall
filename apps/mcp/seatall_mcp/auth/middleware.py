from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from seatall_mcp.auth.context import identity_context
from seatall_mcp.auth.demo_oauth import DemoOAuthError, DemoOAuthService
from seatall_mcp.auth.token_verifier import InvalidAccessToken, JwtIdentityVerifier
from seatall_mcp.config import Settings
from seatall_mcp.models.schemas import CurrentIdentity

ASGIApp = Callable[
    [dict[str, Any], Callable[..., Awaitable[Any]], Callable[..., Awaitable[Any]]],
    Awaitable[None],
]


class IdentityMiddleware:
    """Resolve the authenticated SeatAll user for every protected MCP request."""

    PUBLIC_PATHS = {
        "/health",
        "/.well-known/oauth-protected-resource",
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-authorization-server",
        "/.well-known/openid-configuration",
    }
    PUBLIC_PREFIXES = ("/oauth/",)

    def __init__(
        self,
        app: ASGIApp,
        settings: Settings,
        demo_oauth: DemoOAuthService | None = None,
    ):
        self.app = app
        self.settings = settings
        self.demo_oauth = demo_oauth
        self.jwt_verifier = JwtIdentityVerifier(settings) if settings.auth_mode == "jwt" else None

    async def __call__(self, scope: dict[str, Any], receive: Callable, send: Callable) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] != "http"
            or path in self.PUBLIC_PATHS
            or any(path.startswith(prefix) for prefix in self.PUBLIC_PREFIXES)
        ):
            await self.app(scope, receive, send)
            return

        try:
            identity = self._resolve_identity(scope)
        except (InvalidAccessToken, DemoOAuthError) as exc:
            await self._unauthorized(send, str(exc))
            return

        token = identity_context.set(identity)
        try:
            await self.app(scope, receive, send)
        finally:
            identity_context.reset(token)

    def _resolve_identity(self, scope: dict[str, Any]) -> CurrentIdentity:
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        if self.settings.auth_mode == "dev":
            email = headers.get("x-seatall-user-email", self.settings.seatall_dev_user_email)
            email = email.lower().strip()
            return CurrentIdentity(
                subject=f"dev:{email}",
                email=email,
                display_name=email.split("@", 1)[0].replace(".", " ").title(),
                scopes=frozenset({"seatall:read", "seatall:write"}),
            )

        authorization = headers.get("authorization", "")
        if not authorization.startswith("Bearer "):
            raise InvalidAccessToken("Bearer access token is required")
        raw_token = authorization.removeprefix("Bearer ").strip()

        if self.settings.auth_mode == "demo_oauth":
            if not self.demo_oauth:
                raise InvalidAccessToken("Demo OAuth service is unavailable")
            return self.demo_oauth.verify_access_token(raw_token)

        assert self.jwt_verifier is not None
        return self.jwt_verifier.verify(raw_token)

    async def _unauthorized(self, send: Callable, description: str) -> None:
        metadata_url = self.settings.server_base_url
        metadata_url += "/.well-known/oauth-protected-resource/mcp"
        scopes = " ".join(self.settings.jwt_required_scopes)
        www_authenticate = (
            'Bearer error="invalid_token", '
            f'error_description="{description}", '
            f'resource_metadata="{metadata_url}", '
            f'scope="{scopes}"'
        )
        body = json.dumps({"error": "unauthorized", "error_description": description}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"www-authenticate", www_authenticate.encode("latin-1")),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
