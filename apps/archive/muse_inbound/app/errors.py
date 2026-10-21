"""Errors returned by the A2A interface, in the PACT §6 / A2A error shape."""

from typing import Any


A2A_ERROR_DOMAIN = "a2a-protocol.org"


class ProviderError(Exception):
    """An error that maps to one HTTP response.

    ``reason`` is the A2A ``ErrorInfo.reason`` (PACT §6). Authentication and
    linking failures are not A2A errors in PACT, so they carry no reason.
    """

    def __init__(self, http_status: int, status: str, message: str, reason: str | None = None):
        super().__init__(message)
        self.http_status = http_status
        self.status = status
        self.message = message
        self.reason = reason

    def body(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.http_status, "status": self.status, "message": self.message}
        if self.reason:
            error["details"] = [
                {
                    "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                    "reason": self.reason,
                    "domain": A2A_ERROR_DOMAIN,
                }
            ]
        return {"error": error}


def invalid_params(message: str) -> ProviderError:
    return ProviderError(400, "INVALID_ARGUMENT", message, "INVALID_PARAMS")


def content_type_not_supported(message: str) -> ProviderError:
    return ProviderError(400, "INVALID_ARGUMENT", message, "CONTENT_TYPE_NOT_SUPPORTED")


def task_not_found(message: str) -> ProviderError:
    return ProviderError(404, "NOT_FOUND", message, "TASK_NOT_FOUND")


def internal(message: str) -> ProviderError:
    return ProviderError(500, "INTERNAL", message, "INTERNAL")


def unauthenticated(message: str) -> ProviderError:
    return ProviderError(401, "UNAUTHENTICATED", message)


def not_linked(message: str) -> ProviderError:
    # Not defined by PACT: the agent is genuine, but the user it speaks for has
    # no SeatAll account linked to it.
    return ProviderError(403, "PERMISSION_DENIED", message)
