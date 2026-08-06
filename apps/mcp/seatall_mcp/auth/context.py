from __future__ import annotations

from contextvars import ContextVar

from seatall_mcp.models.schemas import CurrentIdentity


identity_context: ContextVar[CurrentIdentity | None] = ContextVar(
    "seatall_current_identity", default=None
)


class AuthenticationRequired(RuntimeError):
    pass


def get_current_identity() -> CurrentIdentity:
    identity = identity_context.get()
    if identity is None:
        raise AuthenticationRequired("A SeatAll login is required for this tool")
    return identity
