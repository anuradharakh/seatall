"""Pairing a platform user with their Muse agent (Step 2)."""

from datetime import datetime, timezone

from app import pact
from app.config import Settings
from app.errors import A2AError
from app.schemas import ConnectRequest, ConnectResponse, MuseConnection
from app.store import JsonStore


def connect_muse_agent(request: ConnectRequest, *, store: JsonStore, settings: Settings) -> ConnectResponse:
    """Verify a PACT grant and save the user -> Muse agent connection.

    Every attempt for a known user goes into the audit log, including
    rejections. The grant token itself is never stored.
    """
    user_id = request.user_id_in_platform
    store.get_user(user_id)  # 404 for anyone outside the four internal users
    audit = {"type": "pact.connect", "user_id": user_id, "muse_agent_id": request.muse_agent_id}

    try:
        grant = pact.verify_grant_token(
            request.pact_grant_token,
            settings=settings,
            muse_agent_id=request.muse_agent_id,
        )
        connection = MuseConnection(
            muse_agent_id=request.muse_agent_id,
            scopes=list(grant.scopes),
            grant_id=grant.grant_id,
            issuer=grant.issuer,
            grant_expires_at=grant.expires_at,
            connected_at=datetime.now(timezone.utc),
        )
        store.save_connection(user_id, connection)
    except A2AError as exc:
        store.append_audit({**audit, "outcome": "rejected", "error": exc.to_dict()})
        raise

    store.append_audit(
        {
            **audit,
            "outcome": "connected",
            "grant_id": connection.grant_id,
            "scopes": connection.scopes,
            "grant_expires_at": connection.grant_expires_at.isoformat(),
        }
    )
    return ConnectResponse(user_id_in_platform=user_id, **connection.model_dump())


def require_active_connection(store: JsonStore, user_id: str) -> MuseConnection:
    """Return the user's connection, or raise if there is none or its grant expired."""
    connection = store.get_connection(user_id)
    if connection is None:
        raise A2AError(
            409,
            "not_connected",
            f"{user_id} has not connected a Muse agent. Call POST /v1/a2a/connect first.",
        )
    if connection.grant_expires_at <= datetime.now(timezone.utc):
        raise A2AError(
            409,
            "grant_expired",
            f"The PACT grant for {user_id} expired at {connection.grant_expires_at.isoformat()}. "
            "Reconnect with a fresh grant.",
        )
    return connection
