"""SeatAll inbox webhook: an endpoint a Muse agent can POST events to (POC).

    POST /v1/inbox/{token}     token in the URL (for URL-only webhook settings)
    POST /v1/inbox             token as "Authorization: Bearer <token>"
    GET  /v1/inbox/{token}/events       what's been received for that user
    GET  /v1/inbox/{token}/deliveries   raw deliveries, to see Muse's real format

Run with:  uvicorn main:app --port 8097
Print each user's webhook URL:  python show_urls.py https://<your-ngrok-domain>
"""

import hmac
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse

from app.config import INTERNAL_USERS, Settings, load_or_create_tokens, load_settings
from app.payload import interpret
from app.store import JsonStore


@dataclass
class Runtime:
    settings: Settings
    tokens: dict[str, str]
    store: JsonStore

    def user_for(self, token: str | None) -> str | None:
        if not token:
            return None
        for user_id, expected in self.tokens.items():
            if hmac.compare_digest(token.encode(), expected.encode()):
                return user_id
        return None


def build_runtime(settings: Settings) -> Runtime:
    return Runtime(settings, load_or_create_tokens(settings.tokens_path), JsonStore(settings.store_path))


@lru_cache
def get_runtime() -> Runtime:
    return build_runtime(load_settings())


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]

# This app is meant to sit behind a public ngrok URL, so the interactive docs
# are off and every data route requires a user's token.
app = FastAPI(title="SeatAll Muse Webhook", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/v1/inbox/{token}")
async def receive_with_url_token(token: str, request: Request, runtime: RuntimeDep):
    return await _receive(runtime, token, request)


@app.post("/v1/inbox")
async def receive_with_bearer(request: Request, runtime: RuntimeDep,
                              authorization: Annotated[str | None, Header()] = None):
    scheme, _, token = (authorization or "").partition(" ")
    return await _receive(runtime, token if scheme.lower() == "bearer" else None, request)


@app.get("/v1/inbox/{token}/events")
def list_events(token: str, runtime: RuntimeDep):
    user_id = runtime.user_for(token)
    if user_id is None:
        return error(401, "invalid_token", "Unknown webhook token.")
    return {"user_id": user_id, "events": runtime.store.events_for(user_id)}


@app.get("/v1/inbox/{token}/deliveries")
def list_deliveries(token: str, runtime: RuntimeDep, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    user_id = runtime.user_for(token)
    if user_id is None:
        return error(401, "invalid_token", "Unknown webhook token.")
    return {"user_id": user_id, "deliveries": runtime.store.deliveries_for(user_id, limit)}


async def _receive(runtime: Runtime, token: str | None, request: Request):
    settings = runtime.settings
    meta = {"content_type": request.headers.get("content-type"),
            "user_agent": request.headers.get("user-agent")}
    user_id = runtime.user_for(token)
    if user_id is None:
        # Logged without the body: we don't keep content from unauthenticated callers.
        runtime.store.log_rejection({**meta, "outcome": "rejected", "reason": "invalid_token"})
        return error(401, "invalid_token", "Unknown or missing webhook token.")

    raw = await request.body()
    if len(raw) > settings.max_body_bytes:
        runtime.store.log_rejection({**meta, "user_id": user_id, "outcome": "rejected", "reason": "too_large"})
        return error(413, "too_large", f"Body is larger than {settings.max_body_bytes} bytes.")
    if not raw.strip():
        runtime.store.log_rejection({**meta, "user_id": user_id, "outcome": "rejected", "reason": "empty"})
        return error(400, "empty_body", "Send the events as text or JSON.")

    today = datetime.now(ZoneInfo(settings.timezone)).date()
    result = interpret(raw, today=today, timezone=settings.timezone)
    saved = runtime.store.save_delivery(
        user_id,
        {**meta, "outcome": "accepted", "format": result.format,
         "raw_body": raw.decode("utf-8", errors="replace"), "invalid_events": result.invalid_events},
        [event.model_dump(mode="json") for event in result.events],
    )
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
