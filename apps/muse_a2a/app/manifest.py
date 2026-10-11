"""PAP discovery manifest (Step 1)."""

from typing import Any

from app.config import APP_VERSION, REQUIRED_SCOPES, SCOPE_DESCRIPTIONS, SUPPORTED_PROTOCOLS, Settings
from app.pact import GRANT_REQUIRED_CLAIMS


def build_manifest(settings: Settings) -> dict[str, Any]:
    """Describe this agent to personal agents that want to connect to it."""
    base = settings.public_base_url.rstrip("/")
    return {
        "manifest_version": "0.1",
        "agent": {
            "id": settings.agent_id,
            "name": settings.agent_name,
            "description": (
                "Business agent that asks a user's personal AI agent for upcoming local "
                "tech, AI, and music events found in the user's linked social accounts."
            ),
            "role": "business_agent",
            "version": APP_VERSION,
            "operator": {"organization": "SeatAll", "url": base},
        },
        "supported_protocols": list(SUPPORTED_PROTOCOLS),
        "capabilities": {
            "required_scopes": list(REQUIRED_SCOPES),
            "scopes": dict(SCOPE_DESCRIPTIONS),
            "access": "read_only",
        },
        "auth": {
            "grant_token": {
                "format": "JWT",
                "accepted_issuers": [settings.muse_issuer],
                "audience": settings.agent_id,
                "required_claims": GRANT_REQUIRED_CLAIMS,
            },
        },
        "endpoints": {
            "manifest": f"{base}/.well-known/pap-manifest.json",
            "connect": {
                "method": "POST",
                "url": f"{base}/v1/a2a/connect",
                "content_type": "application/json",
            },
        },
    }
