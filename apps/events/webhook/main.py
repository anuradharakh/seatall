"""SeatAll inbox webhook: an endpoint a Muse agent can POST events to (Alberto's prototype, now writing to Postgres).

    POST /v1/inbox/{token}     token in the URL (for URL-only webhook settings)
    POST /v1/inbox             token as "Authorization: Bearer <token>"
    GET  /v1/inbox/{token}/events       what's been received for that user
    GET  /v1/inbox/{token}/deliveries   raw deliveries, to see Muse's real format

Each delivery is logged in events.muse_deliveries, its events land in events.muse_events, and the muse source is compiled into
events.seatall_events straight away. Run from apps/events:  uvicorn webhook.main:app --port 8097
Print each user's webhook URL:  python -m scripts.muse_show_urls https://<your-ngrok-domain>
"""

import hmac
import logging
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Engine

from app import compile as compile_events
from app.db import get_engine
from app.sources.muse import MuseAdapter, store
from app.sources.muse.payload import interpret
from app.sources.muse.settings import INTERNAL_USERS, Settings, load_or_create_tokens, load_settings

log = logging.getLogger("muse_webhook")


@dataclass
class Runtime:
    settings: Settings
    tokens: dict[str, str]
    engine: Engine

    def user_for(self, token: str | None) -> str | None:
        if not token:
            return None
        for user_id, expected in self.tokens.items():
            if hmac.compare_digest(token.encode(), expected.encode()):
                return user_id
        return None


def build_runtime(settings: Settings, engine: Engine | None = None) -> Runtime:
    return Runtime(settings, load_or_create_tokens(settings.tokens_path), engine or get_engine())


@lru_cache
def get_runtime() -> Runtime:
    return build_runtime(load_settings())


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]

# This app is meant to sit behind a public ngrok URL, so the interactive docs are off and every data route requires a user's token.
app = FastAPI(title="SeatAll Muse Webhook", version="0.2.0", docs_url=None, redoc_url=None, openapi_url=None)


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
    user_id = runtime.user_for(token)
    if user_id is None:
        return error(401, "invalid_token", "Unknown webhook token.")
    return {"user_id": user_id, "events": jsonable(store.events_for(runtime.engine, user_id))}


@app.get("/v1/inbox/{token}/deliveries")
def list_deliveries(token: str, runtime: RuntimeDep, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    user_id = runtime.user_for(token)
    if user_id is None:
        return error(401, "invalid_token", "Unknown webhook token.")
    return {"user_id": user_id, "deliveries": jsonable(store.deliveries_for(runtime.engine, user_id, limit))}


def jsonable(rows: list[dict]) -> list[dict]:
    return [{k: (v.isoformat() if hasattr(v, "isoformat") else str(v) if k.endswith("_id") else v) for k, v in row.items()} for row in rows]


async def _receive(runtime: Runtime, token: str | None, request: Request):
    settings = runtime.settings
    meta = {"content_type": request.headers.get("content-type"), "user_agent": request.headers.get("user-agent")}
    user_id = runtime.user_for(token)
    if user_id is None:
        # Logged without the body: we don't keep content from unauthenticated callers.
        store.log_rejection(runtime.engine, {**meta, "reason": "invalid_token"})
        return error(401, "invalid_token", "Unknown or missing webhook token.")

    raw = await request.body()
    if len(raw) > settings.max_body_bytes:
        store.log_rejection(runtime.engine, {**meta, "user_id": user_id, "reason": "too_large"})
        return error(413, "too_large", f"Body is larger than {settings.max_body_bytes} bytes.")
    if not raw.strip():
        store.log_rejection(runtime.engine, {**meta, "user_id": user_id, "reason": "empty"})
        return error(400, "empty_body", "Send the events as text or JSON.")

    today = datetime.now(ZoneInfo(settings.timezone)).date()
    result = interpret(raw, today=today, timezone=settings.timezone)
    saved = store.save_delivery(
        runtime.engine, user_id,
        {**meta, "format": result.format, "raw_body": raw.decode("utf-8", errors="replace"), "invalid_events": result.invalid_events},
        [event.model_dump(mode="json") for event in result.events],
    )
    try:
        compile_events.compile_source(runtime.engine, MuseAdapter())      # the app's table, from what is now landed
    except Exception:                                                      # the delivery is already kept: never lose it to a compile error
        log.exception("compiling muse events failed")
    name = INTERNAL_USERS[user_id]
    titles = [event["title"] for event in saved["saved"]]
    return {
        "status": "received",
        "delivery_id": saved["delivery_id"],
        "user": name,
        "events_saved": len(titles),
        "duplicates_skipped": len(saved["duplicates"]),
        "invalid_events": len(result.invalid_events),
        "saved_titles": titles,
        "message": (f"Saved {len(titles)} event(s) for {name}." if titles or saved["duplicates"]
                    else "Received, but no events were found in it. The message was kept for review."),
    }
