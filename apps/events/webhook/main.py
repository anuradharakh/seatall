"""SeatAll inbox webhook: an endpoint a Muse agent can POST events to (Alberto's prototype, now writing to Postgres).

    POST /v1/inbox/{token}     token in the URL (for URL-only webhook settings)
    POST /v1/inbox             token as "Authorization: Bearer <token>"
    GET  /v1/inbox/{token}/events       what's been received
    GET  /v1/inbox/{token}/deliveries   raw deliveries, to see Muse's real format

One Muse account sends everything: one secret, MUSE_WEBHOOK_TOKEN (.env locally, Secret Manager in prod), and every delivery
is stored under the sender `muse`. Without a token of at least 32 characters every call answers 503: never open to anyone.

MUSE_INBOX=db (default): each delivery is logged in events.muse_deliveries, its events land in events.muse_events, and the
muse source is compiled into events.seatall_events straight away.
MUSE_INBOX=gcs (Cloud Run before Cloud SQL): no database at all. A delivery that passes the checks is saved as a file in the
bucket MUSE_INBOX_BUCKET and answered 202; `muse-pull` loads the files later. Refusals are logged, without their body.
Run from apps/events:  uvicorn webhook.main:app --port 8097
Muse's webhook URL is  https://<public host>/v1/inbox/<MUSE_WEBHOOK_TOKEN>
"""

import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Engine

from app import compile as compile_events
from app.db import get_engine
from app.sources.muse import MuseAdapter, inbox, store
from app.sources.muse.payload import interpret
from app.sources.muse.settings import SENDER, Settings, load_settings

log = logging.getLogger("muse_webhook")


@dataclass
class Runtime:
    settings: Settings
    engine: Engine | None            # db mode
    inbox: inbox.GcsInbox | None     # gcs mode

    def refusal(self, token: str | None) -> JSONResponse | None:
        """None when the token is Muse's; otherwise the error to answer with."""
        if not self.settings.configured:
            return error(503, "not_configured", "The webhook has no token configured.")
        if not self.settings.accepts(token):
            return error(401, "invalid_token", "Unknown or missing webhook token.")
        return None


def build_runtime(settings: Settings, engine: Engine | None = None, bucket: inbox.GcsInbox | None = None) -> Runtime:
    if settings.inbox == "gcs":
        return Runtime(settings, None, bucket or inbox.GcsInbox(settings.bucket))
    return Runtime(settings, engine or get_engine(), None)


@lru_cache
def get_runtime() -> Runtime:
    return build_runtime(load_settings())


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]

@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_runtime()                    # read the settings at start: a bad MUSE_INBOX or a missing bucket stops the service here
    yield


# This app sits behind a public URL (ngrok locally, Cloud Run later), so the interactive docs are off and every data route needs the token.
app = FastAPI(title="SeatAll Muse Webhook", version="0.3.0", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/v1/inbox/{token}")
async def receive_with_url_token(token: str, request: Request, runtime: RuntimeDep):
    return await _receive(runtime, token, request)


@app.post("/v1/inbox")
async def receive_with_bearer(request: Request, runtime: RuntimeDep, authorization: Annotated[str | None, Header()] = None):
    scheme, _, token = (authorization or "").partition(" ")
    return await _receive(runtime, token if scheme.lower() == "bearer" else None, request)


@app.get("/v1/inbox/{token}/events")
def list_events(token: str, runtime: RuntimeDep):
    if refused := runtime.refusal(token) or no_database(runtime):
        return refused
    return {"events": jsonable(store.events_for(runtime.engine, SENDER))}


@app.get("/v1/inbox/{token}/deliveries")
def list_deliveries(token: str, runtime: RuntimeDep, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    if refused := runtime.refusal(token) or no_database(runtime):
        return refused
    return {"deliveries": jsonable(store.deliveries_for(runtime.engine, SENDER, limit))}


def no_database(runtime: Runtime) -> JSONResponse | None:
    return error(404, "not_found", "Saved events are read from the database; this webhook has none (MUSE_INBOX=gcs).") if runtime.engine is None else None


def reject(runtime: Runtime, meta: dict, reason: str) -> None:
    """Note a refused delivery, never its body: in muse_deliveries in db mode, in the service log in gcs mode."""
    if runtime.engine is None:
        log.warning("muse delivery refused: %s (content type %s)", reason, meta.get("content_type"))
    else:
        store.log_rejection(runtime.engine, {**meta, "reason": reason})


def jsonable(rows: list[dict]) -> list[dict]:
    return [{k: (v.isoformat() if hasattr(v, "isoformat") else str(v) if k.endswith("_id") else v) for k, v in row.items()} for row in rows]


async def _receive(runtime: Runtime, token: str | None, request: Request):
    settings = runtime.settings
    meta = {"content_type": request.headers.get("content-type"), "user_agent": request.headers.get("user-agent")}
    if refused := runtime.refusal(token):
        # Logged without the body: we don't keep content from unauthenticated callers.
        reject(runtime, meta, "not_configured" if refused.status_code == 503 else "invalid_token")
        return refused

    raw = await request.body()
    if len(raw) > settings.max_body_bytes:
        reject(runtime, {**meta, "user_ref": SENDER}, "too_large")
        return error(413, "too_large", f"Body is larger than {settings.max_body_bytes} bytes.")
    if not raw.strip():
        reject(runtime, {**meta, "user_ref": SENDER}, "empty")
        return error(400, "empty_body", "Send the events as text or JSON.")

    today = datetime.now(ZoneInfo(settings.timezone)).date()
    result = interpret(raw, today=today, timezone=settings.timezone)
    if runtime.inbox is not None:
        return _queue(runtime, meta, raw, result)
    saved = store.save_delivery(
        runtime.engine, SENDER,
        {**meta, "format": result.format, "raw_body": raw.decode("utf-8", errors="replace"), "invalid_events": result.invalid_events},
        [event.model_dump(mode="json") for event in result.events],
    )
    try:
        compile_events.compile_source(runtime.engine, MuseAdapter())      # the app's table, from what is now landed
    except Exception:                                                      # the delivery is already kept: never lose it to a compile error
        log.exception("compiling muse events failed")
    titles = [event["title"] for event in saved["saved"]]
    return {
        "status": "received",
        "delivery_id": saved["delivery_id"],
        "events_saved": len(titles),
        "events_updated": len(saved["updated"]),
        "duplicates_skipped": len(saved["duplicates"]),
        "invalid_events": len(result.invalid_events),
        "invalid_details": result.invalid_events,                  # [{index, errors: [{field, message}]}], no values echoed
        "saved_titles": titles,
        "message": (f"Saved {len(titles)} event(s), updated {len(saved['updated'])}." if titles or saved["updated"] or saved["duplicates"]
                    else "Received, but no events were found in it. The message was kept for review."),
    }


def _queue(runtime: Runtime, meta: dict, raw: bytes, result) -> JSONResponse:
    """gcs mode: keep the delivery as a file for muse-pull. New, updated and duplicate are told apart at the pull."""
    received_at = datetime.now(timezone.utc)
    name = inbox.file_name(received_at)
    try:
        runtime.inbox.save(name, inbox.file_body(received_at, meta, raw))
    except Exception:
        log.exception("saving the muse delivery to the bucket failed")
        return error(503, "storage_unavailable", "The delivery could not be kept. Send it again.")
    titles = [event.title for event in result.events]
    return JSONResponse(status_code=202, content={
        "status": "queued",
        "delivery_id": name,
        "events_queued": len(titles),
        "invalid_events": len(result.invalid_events),
        "invalid_details": result.invalid_events,
        "queued_titles": titles,
        "message": (f"Queued {len(titles)} event(s); they show in the app after the next pull." if titles
                    else "Received, but no events were found in it. The message was kept for review."),
    })
