"""SeatAll Social Event Inbox: a PACT provider that Meta Muse calls over A2A (POC).

    GET  /.well-known/agent-card.json   A2A Agent Card (PACT §2.1)
    GET  /.well-known/jwks.json         public key for our signed receipts
    POST /a2a/message:send              Muse shares events as text (PACT §4)

Run with:  uvicorn main:app --reload --port 8096
"""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app.agent_card import build_agent_card
from app.config import APP_VERSION, load_settings
from app.errors import ProviderError, invalid_params, task_not_found
from app.inbox import Runtime, get_runtime, handle_message_send
from app.keys import public_jwks


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]

app = FastAPI(
    title="SeatAll Social Event Inbox",
    version=APP_VERSION,
    description=(
        "PACT provider for Meta Muse (POC). Personal agents send events as text over A2A; "
        "SeatAll extracts, stores, and acknowledges them with a signed receipt. Read-only "
        "toward the user. Muse is simulated; no Meta endpoint is ever called."
    ),
)


@app.exception_handler(ProviderError)
async def provider_error_handler(_, exc: ProviderError):
    return JSONResponse(status_code=exc.http_status, content=exc.body())


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/.well-known/agent-card.json", tags=["discovery"])
def agent_card(runtime: RuntimeDep):
    return build_agent_card(runtime.settings)


@app.get("/.well-known/jwks.json", tags=["discovery"])
def receipt_jwks(runtime: RuntimeDep):
    return public_jwks(runtime.receipt_key)


@app.post("/a2a/message:send", tags=["a2a"])
async def message_send(
    request: Request,
    runtime: RuntimeDep,
    authorization: Annotated[str | None, Header()] = None,
):
    """Receive events a personal agent shares as text, and reply with a signed receipt."""
    try:
        body = json.loads(await request.body())
    except ValueError:
        body = None  # rejected (and audited) as INVALID_PARAMS after authentication
    # Extraction may call an LLM, so keep it off the event loop.
    return await run_in_threadpool(handle_message_send, runtime, authorization, body)


@app.get("/a2a/tasks", tags=["a2a"])
def list_tasks(page_size: Annotated[int, Query(alias="pageSize")] = 50):
    """PACT §4: providers return an empty ListTasksResponse; this one creates no tasks."""
    if not 1 <= page_size <= 100:
        raise invalid_params("pageSize must be between 1 and 100.")
    return {"tasks": [], "nextPageToken": "", "pageSize": page_size, "totalSize": 0}


@app.get("/a2a/tasks/{task_id}", tags=["a2a"])
def get_task(task_id: str):
    raise task_not_found(f"Task {task_id} not found.")


@app.post("/a2a/tasks/{task_id}:cancel", tags=["a2a"])
def cancel_task(task_id: str):
    raise task_not_found(f"Task {task_id} not found.")


debug = APIRouter(prefix="/v1/debug", tags=["debug"])


@debug.get("/state")
def state(runtime: RuntimeDep):
    return runtime.store.summary()


@debug.get("/users/{user_id}/events")
def user_events(user_id: str, runtime: RuntimeDep):
    if user_id not in {user.user_id for user in runtime.settings.internal_users}:
        return JSONResponse(status_code=404, content={"error": {"code": "unknown_user", "message": f"{user_id!r} is not a test user."}})
    return runtime.store.events_for(user_id)


@debug.get("/audit")
def audit(runtime: RuntimeDep, user_id: str | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 50):
    return runtime.store.audit_log(user_id=user_id, limit=limit)


@debug.post("/reset")
def reset(runtime: RuntimeDep):
    runtime.store.reset()
    return {"status": "reset"}


if load_settings().enable_debug_routes:
    app.include_router(debug)
