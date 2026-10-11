"""Social Event Indexer Agent: a PACT business agent for Meta Muse (POC).

    Step 1  GET  /.well-known/pap-manifest.json         discovery manifest
    Step 2  POST /v1/a2a/connect                        pair a user with their Muse agent
    Step 3  app/muse_client.py                          request_social_events_from_muse()
    Step 4  POST /v1/debug/users/{user_id}/social-events  trigger Step 3 for one user
            (or run: python trigger.py user_001)

Run with:  uvicorn main:app --reload --port 8095
"""

from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Query
from fastapi.responses import JSONResponse

from app import mock_muse
from app.config import APP_VERSION, Settings, get_settings
from app.connections import connect_muse_agent
from app.errors import A2AError
from app.manifest import build_manifest
from app.muse_client import request_social_events_from_muse
from app.schemas import (
    ConnectRequest,
    ConnectResponse,
    MockGrantRequest,
    MockGrantResponse,
    SocialEventsResult,
)
from app.store import JsonStore, get_store


SettingsDep = Annotated[Settings, Depends(get_settings)]
StoreDep = Annotated[JsonStore, Depends(get_store)]

app = FastAPI(
    title="Social Event Indexer Agent",
    version=APP_VERSION,
    description=(
        "SeatAll business agent that connects to users' Meta Muse agents over A2A "
        "with PACT consent, and requests social events of interest. Read-only. "
        "Tokens are mock-signed and Muse is simulated unless configured otherwise."
    ),
)


@app.exception_handler(A2AError)
async def a2a_error_handler(_, exc: A2AError):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.to_dict()})


@app.get("/")
def root(settings: SettingsDep):
    return {
        "service": settings.agent_name,
        "version": APP_VERSION,
        "manifest": "/.well-known/pap-manifest.json",
        "muse_gateway_mode": settings.muse_gateway_mode,
        "docs": "/docs",
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/.well-known/pap-manifest.json", tags=["discovery"])
def pap_manifest(settings: SettingsDep):
    """Step 1: public PAP discovery manifest."""
    return build_manifest(settings)


@app.post("/v1/a2a/connect", response_model=ConnectResponse, tags=["a2a"])
def connect(request: ConnectRequest, store: StoreDep, settings: SettingsDep):
    """Step 2: pair a platform user with their Muse agent.

    Verifies the PACT grant token (signature, issuer, audience, expiry, subject,
    scopes) and saves the connection. The token itself is not stored.
    """
    return connect_muse_agent(request, store=store, settings=settings)


debug = APIRouter(prefix="/v1/debug", tags=["debug"])


@debug.post("/mock-grant", response_model=MockGrantResponse)
def create_mock_grant(request: MockGrantRequest, settings: SettingsDep):
    """Mint a mock PACT grant, as Meta's consent screen would, for testing /v1/a2a/connect."""
    token = mock_muse.mint_mock_grant(
        settings,
        request.muse_agent_id,
        scopes=request.scopes,
        ttl_seconds=request.ttl_seconds,
        issuer=request.issuer,
    )
    return MockGrantResponse(pact_grant_token=token)


@debug.post("/users/{user_id}/social-events", response_model=SocialEventsResult)
async def trigger_social_events(user_id: str, store: StoreDep, settings: SettingsDep):
    """Step 4: run request_social_events_from_muse for one user."""
    return await request_social_events_from_muse(user_id, store=store, settings=settings)


@debug.get("/state")
def state(store: StoreDep):
    return store.summary()


@debug.get("/audit")
def audit(
    store: StoreDep,
    user_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
):
    return store.audit_log(user_id=user_id, limit=limit)


@debug.post("/reset")
def reset(store: StoreDep):
    """Drop all connections and audit entries."""
    store.reset()
    return {"status": "reset"}


if get_settings().enable_debug_routes:
    app.include_router(debug)
