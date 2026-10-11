from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config import REQUIRED_SCOPES


# The Muse agent id is placed in the gateway URL, so keep it to URL-safe characters.
MUSE_AGENT_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$"
DEFAULT_MOCK_GRANT_TTL_SECONDS = 7 * 24 * 3600


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- Step 2: connection -------------------------------------------------------


class ConnectRequest(StrictModel):
    user_id_in_platform: str = Field(min_length=1, max_length=64)
    muse_agent_id: str = Field(pattern=MUSE_AGENT_ID_PATTERN)
    pact_grant_token: str = Field(min_length=1, max_length=8192)


class MuseConnection(BaseModel):
    """What the store keeps per user. The grant token itself is never stored."""

    muse_agent_id: str
    scopes: list[str]
    grant_id: str
    issuer: str
    grant_expires_at: datetime
    connected_at: datetime


class ConnectResponse(MuseConnection):
    status: Literal["connected"] = "connected"
    user_id_in_platform: str


# --- Step 3: A2A exchange with Muse -------------------------------------------


class SocialEvent(BaseModel):
    """One event Muse found in the user's feeds. Extra fields are kept."""

    model_config = ConfigDict(extra="allow")

    event_id: str
    title: str
    category: str
    starts_at: datetime
    venue_name: str | None = None
    city: str | None = None
    source_platform: str
    source_url: str | None = None
    source_author: str | None = None
    summary: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)


class A2APart(BaseModel):
    model_config = ConfigDict(extra="allow")

    text: str | None = None
    data: dict[str, Any] | None = None


class A2AMessage(BaseModel):
    model_config = ConfigDict(extra="allow")

    role: str
    parts: list[A2APart]
    metadata: dict[str, Any] = Field(default_factory=dict)


class PactReceipt(BaseModel):
    """PACT §5.6 receipt: a compact JWS plus a readable copy of its claims."""

    jws: str
    claims: dict[str, Any]


class A2AResponse(BaseModel):
    """The parts of an A2A ``message:send`` reply this client reads."""

    model_config = ConfigDict(extra="allow")

    message: A2AMessage

    def events_payload(self) -> list[Any]:
        """The ``events`` list from the first data part, exactly as Muse sent it."""
        for part in self.message.parts:
            if part.data is not None and isinstance(part.data.get("events"), list):
                return part.data["events"]
        raise LookupError("Reply has no data part containing an 'events' list.")

    def receipt(self) -> PactReceipt:
        return PactReceipt.model_validate(self.message.metadata["pact.receipt"])


class SocialEventsResult(BaseModel):
    transaction_id: str
    user_id: str
    muse_agent_id: str
    event_count: int
    events: list[SocialEvent]
    signed_receipt: str
    receipt_claims: dict[str, Any]
    audit_id: str


# --- Debug helpers --------------------------------------------------------------


class MockGrantRequest(StrictModel):
    muse_agent_id: str = Field(pattern=MUSE_AGENT_ID_PATTERN)
    scopes: list[str] = Field(default_factory=lambda: list(REQUIRED_SCOPES))
    ttl_seconds: int = Field(
        default=DEFAULT_MOCK_GRANT_TTL_SECONDS,
        ge=-3600,
        le=30 * 24 * 3600,
        description="Negative values mint an already-expired grant for testing.",
    )
    issuer: str | None = Field(
        default=None,
        description="Override the iss claim to test untrusted issuers.",
    )


class MockGrantResponse(BaseModel):
    pact_grant_token: str
