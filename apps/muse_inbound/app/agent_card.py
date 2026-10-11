"""A2A Agent Card with the fields PACT §2.1 requires (Step 1)."""

from typing import Any

from app.config import APP_VERSION, Settings


def build_agent_card(settings: Settings) -> dict[str, Any]:
    base = settings.public_base_url.rstrip("/")
    return {
        "name": "SeatAll Social Event Inbox",
        "description": (
            "Send SeatAll events you've saved or been looking at, written as plain text. "
            "SeatAll reads the events and stores them for your outing planning. It never "
            "books, buys, or posts anything."
        ),
        "supportedInterfaces": [
            {"url": settings.interface_url, "protocolBinding": "HTTP+JSON", "protocolVersion": "1.0"}
        ],
        "provider": {"organization": "SeatAll", "url": base},
        "version": APP_VERSION,
        "capabilities": {"streaming": False, "pushNotifications": False, "extendedAgentCard": False},
        "securitySchemes": {
            "paJwt": {"httpAuthSecurityScheme": {"scheme": "Bearer", "bearerFormat": "JWT"}}
        },
        # paJwt only: no userDelegation scheme, because sharing events needs no grant.
        "securityRequirements": [{"schemes": {"paJwt": {"list": []}}}],
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [
            {
                "id": "share_events",
                "name": "Share events",
                "description": (
                    "Tell SeatAll about upcoming events the user is interested in, such as "
                    "tech, AI, or music events from their Instagram or Threads. Include the "
                    "name, date and time, venue, and a link for each event when you have them."
                ),
                "tags": ["events", "social", "inbox"],
                "examples": [
                    "Here are events Alberto saved on Instagram: AI Builders Night at West Loop "
                    "Innovation Hub, Thu Oct 15, 6:30 PM https://www.instagram.com/p/..."
                ],
            }
        ],
    }
