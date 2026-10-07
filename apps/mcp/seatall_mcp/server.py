from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlparse

import uvicorn
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

from seatall_mcp.auth.demo_oauth import oauth_routes
from seatall_mcp.auth.middleware import IdentityMiddleware
from seatall_mcp.config import get_settings
from seatall_mcp.container import get_container
from seatall_mcp.tools import register_tools

settings = get_settings()
container = get_container()

mcp = MCPServer(
    "SeatAll Group Planning",
    instructions=(
        "Use SeatAll tools for authenticated restaurant and event group planning. "
        "The current user is established by the SeatAll login flow and maps to the "
        "original API demo user IDs user_001 through user_004. Never ask for "
        "organizer_id or current user_id. First use who_am_i and list_my_groups "
        "when the user's account or group is unclear."
    ),
)

register_tools(mcp)


# Read the public hostname from MCP_PUBLIC_URL.
#
# Example:
# MCP_PUBLIC_URL=https://clarify-steep-unluckily.ngrok-free.dev/mcp
public_url = urlparse(settings.mcp_public_url)
public_host = public_url.hostname
public_origin = f"{public_url.scheme}://{public_url.netloc}"

allowed_hosts = [
    "127.0.0.1",
    "127.0.0.1:*",
    "localhost",
    "localhost:*",
]

allowed_origins = [
    "http://127.0.0.1:8001",
    "http://localhost:8001",
    "https://chatgpt.com",
]

if public_host:
    # MCP Host matching is exact, so include both forms.
    allowed_hosts.extend(
        [
            public_host,
            f"{public_host}:*",
        ]
    )

    allowed_origins.append(public_origin)


transport_security = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=allowed_hosts,
    allowed_origins=allowed_origins,
)


mcp_app = mcp.streamable_http_app(
    stateless_http=True,
    json_response=True,
    transport_security=transport_security,
)


async def health(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "service": "seatall-mcp",
            "auth_mode": settings.auth_mode,
            "seeded_demo_users": settings.seed_demo_data,
            "public_host": public_host,
        }
    )


async def protected_resource_metadata(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "resource": settings.mcp_public_url,
            "authorization_servers": [settings.server_base_url],
            "scopes_supported": settings.jwt_required_scopes,
            "bearer_methods_supported": ["header"],
            "resource_documentation": (
                f"{settings.server_base_url}/health"
            ),
        }
    )


metadata, register, authorize, token = oauth_routes(
    container.demo_oauth,
    settings,
)


@asynccontextmanager
async def lifespan(_: Starlette) -> AsyncIterator[None]:
    async with mcp.session_manager.run():
        yield


_base_app = Starlette(
    routes=[
        Route(
            "/health",
            endpoint=health,
            methods=["GET"],
        ),
        Route(
            "/.well-known/oauth-protected-resource/mcp",
            endpoint=protected_resource_metadata,
            methods=["GET"],
        ),
        Route(
            "/.well-known/oauth-protected-resource",
            endpoint=protected_resource_metadata,
            methods=["GET"],
        ),
        Route(
            "/.well-known/oauth-authorization-server",
            endpoint=metadata,
            methods=["GET"],
        ),
        Route(
            "/.well-known/openid-configuration",
            endpoint=metadata,
            methods=["GET"],
        ),
        Route(
            "/oauth/register",
            endpoint=register,
            methods=["POST"],
        ),
        Route(
            "/oauth/authorize",
            endpoint=authorize,
            methods=["GET", "POST"],
        ),
        Route(
            "/oauth/token",
            endpoint=token,
            methods=["POST"],
        ),
        Mount("/", app=mcp_app),
    ],
    lifespan=lifespan,
)

app = IdentityMiddleware(
    _base_app,
    settings,
    container.demo_oauth,
)


def main() -> None:
    uvicorn.run(
        "seatall_mcp.server:app",
        host=settings.mcp_host,
        port=settings.mcp_port,
        reload=False,
    )


if __name__ == "__main__":
    main()