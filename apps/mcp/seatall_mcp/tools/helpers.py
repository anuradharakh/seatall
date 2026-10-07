from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from seatall_mcp.auth.context import AuthenticationRequired, get_current_identity
from seatall_mcp.container import get_container


def with_current_user(action: Callable[[dict], Any]) -> dict[str, Any]:
    try:
        identity = get_current_identity()
        user = get_container().identity_service.ensure_user(identity)
        return {"ok": True, "data": action(user)}
    except (AuthenticationRequired, PermissionError, ValueError, ValidationError) as exc:
        return {"ok": False, "error": type(exc).__name__, "message": str(exc)}
