"""Handling one inbound ``message:send``: authenticate, validate, extract, store, reply."""

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from cryptography.hazmat.primitives.asymmetric import ec

from app import mock_muse
from app.a2a import build_reply, parse_send_request
from app.auth import verify_personal_agent_jwt
from app.config import RegisteredAgent, Settings, load_settings
from app.errors import ProviderError, internal, invalid_params
from app.extraction import EventExtractor, ExtractionError, build_extractor
from app.keys import JwksKeyResolver, fetcher_for, key_id, load_or_create_es256_key
from app.receipts import args_hash, sign_receipt
from app.store import JsonStore, utc_now_iso


@dataclass
class Runtime:
    settings: Settings
    store: JsonStore
    agents: dict[str, RegisteredAgent]
    resolvers: dict[str, JwksKeyResolver]
    receipt_key: ec.EllipticCurvePrivateKey
    extractor: EventExtractor

    @property
    def receipt_kid(self) -> str:
        return key_id(self.receipt_key)


def build_runtime(settings: Settings, extractor: EventExtractor | None = None) -> Runtime:
    mock_muse.mock_muse_key(settings)  # make sure the mock agent's JWKS file exists
    agents = settings.registered_agents()
    return Runtime(
        settings=settings,
        store=JsonStore(settings.store_path, settings.internal_users),
        agents=agents,
        resolvers={issuer: JwksKeyResolver(fetcher_for(agent.jwks_uri)) for issuer, agent in agents.items()},
        receipt_key=load_or_create_es256_key(settings.keys_dir / "provider_receipts_es256.pem"),
        extractor=extractor or build_extractor(settings),
    )


@lru_cache
def get_runtime() -> Runtime:
    return build_runtime(load_settings())


def handle_message_send(runtime: Runtime, authorization: str | None, body: Any) -> dict[str, Any]:
    """Process one call. Every call is audited, accepted or rejected."""
    settings, store = runtime.settings, runtime.store
    audit: dict[str, Any] = {"audit_id": str(uuid4()), "type": "a2a.message_send"}
    try:
        caller = verify_personal_agent_jwt(
            authorization, settings=settings, agents=runtime.agents, resolvers=runtime.resolvers
        )
        audit.update(issuer=caller.issuer, sub=caller.sub, user_id=caller.user_id, jti=caller.jti)
        message = parse_send_request(body, max_chars=settings.max_message_chars)
        audit.update(message_id=message.message_id, text=message.text)

        if (previous := store.stored_reply(caller.user_id, message.message_id)) is not None:
            store.append_audit({**audit, "outcome": "replayed"})
            return previous  # same messageId again: return the original reply
        if message.context_id is not None and store.context_owner(message.context_id) != caller.user_id:
            raise invalid_params("Unknown contextId.")

        today = datetime.now(ZoneInfo(settings.timezone)).date()
        try:
            events = runtime.extractor.extract(message.text, today=today)
        except ExtractionError as exc:
            raise internal("Could not read events from the message.") from exc
    except ProviderError as exc:
        store.append_audit({**audit, "outcome": "rejected", "error": exc.body()["error"]})
        raise

    received_at = utc_now_iso()
    records = [
        {"event_id": str(uuid4()), "received_at": received_at, "message_id": message.message_id,
         "audit_id": audit["audit_id"], **event.model_dump(mode="json")}
        for event in events
    ]
    context_id = message.context_id or str(uuid4())
    name = store.display_name(caller.user_id)

    def make_reply(saved: list[dict], duplicates: list[dict]) -> dict[str, Any]:
        receipt = sign_receipt(
            private_key=runtime.receipt_key,
            kid=runtime.receipt_kid,
            user_id=caller.user_id,
            pa=caller.issuer,
            brand=settings.interface_url,
            actions=[{"tool": "save_shared_events", "argsHash": args_hash(message.text)}],
        )
        return build_reply(
            reply_id=f"r-{uuid4()}",
            context_id=context_id,
            text=_reply_text(name, saved, duplicates),
            receipt=receipt,
        )

    return store.commit_message(
        user_id=caller.user_id,
        message_id=message.message_id,
        context_id=context_id,
        events=records,
        audit={**audit, "outcome": "accepted", "extractor": runtime.extractor.name, "event_count": len(records)},
        make_reply=make_reply,
    )


def _reply_text(name: str, saved: list[dict], duplicates: list[dict]) -> str:
    if not saved and not duplicates:
        return "I couldn't find any events in that message, so nothing was saved."
    lines = []
    if saved:
        lines.append(f"Saved {len(saved)} event{'s' if len(saved) != 1 else ''} to {name}'s SeatAll inbox:")
        lines.extend(f"- {_describe(event)}" for event in saved)
    if duplicates:
        lines.append(f"Already saved, skipped: {', '.join(event['title'] for event in duplicates)}.")
    lines.append("Nothing was booked or shared.")
    return "\n".join(lines)


def _describe(event: dict) -> str:
    details = []
    if event.get("starts_at"):
        when = datetime.fromisoformat(event["starts_at"])
        details.append(f"{when:%a %b} {when.day}, {when:%I:%M %p}".replace(" 0", " "))
    elif event.get("start_date"):
        day = datetime.fromisoformat(event["start_date"])
        details.append(f"{day:%a %b} {day.day}, time not given")
    if event.get("venue"):
        details.append(event["venue"])
    return f"{event['title']} ({'; '.join(details)})" if details else event["title"]
