"""Turn whatever Muse posts into events.

Muse's webhook payload format isn't documented, so this accepts anything:

* JSON with an ``events`` list of objects (format v1, a top-level ``version`` is allowed): each is validated directly.
* JSON with text in a common field (``text``, ``message``, ``content``,
  ``body``, ``prompt``, ``summary``, at any depth): the text is run through
  the extractor.
* Any other JSON: all its string values are joined and extracted from.
* Plain text (or any non-JSON body): extracted from directly.

The raw body is always kept for audit, so once we see Muse's real payload
we can tighten this up.
"""

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from app.sources.muse.extraction.base import ExtractedEvent
from app.sources.muse.extraction.heuristic import HeuristicEventExtractor


TEXT_FIELDS = ("text", "message", "content", "body", "prompt", "summary")


@dataclass
class Interpreted:
    format: str  # "structured", "json_text", "json_strings", or "text"
    events: list[ExtractedEvent]
    text: str | None = None
    invalid_events: list[dict[str, Any]] = field(default_factory=list)


def interpret(raw: bytes, *, today: date, timezone: str) -> Interpreted:
    extractor = HeuristicEventExtractor(timezone)
    decoded = raw.decode("utf-8", errors="replace")
    try:
        data = json.loads(decoded)
    except ValueError:
        return Interpreted("text", extractor.extract(decoded, today=today), text=decoded)

    if isinstance(data, dict) and isinstance(data.get("events"), list):
        return _structured(data["events"], ZoneInfo(timezone))
    text = _find_text(data)
    if text is not None:
        return Interpreted("json_text", extractor.extract(text, today=today), text=text)
    text = "\n".join(_all_strings(data))
    return Interpreted("json_strings", extractor.extract(text, today=today), text=text)


def _structured(items: list[Any], tz: ZoneInfo) -> Interpreted:
    result = Interpreted("structured", [])
    for index, item in enumerate(items):
        try:
            result.events.append(ExtractedEvent.model_validate(_with_local_zone(item, tz)))
        except ValidationError as exc:
            errors = [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()]
            result.invalid_events.append({"index": index, "errors": errors})
    return result


def _with_local_zone(item: Any, tz: ZoneInfo) -> Any:
    """A start or end time without a UTC offset is taken as local time."""
    if not isinstance(item, dict):
        return item
    item = dict(item)
    for key in ("starts_at", "ends_at"):
        if isinstance(item.get(key), str):
            try:
                moment = datetime.fromisoformat(item[key])
            except ValueError:
                continue  # let validation report it
            if moment.tzinfo is None:
                item[key] = moment.replace(tzinfo=tz)
    return item


def _find_text(data: Any) -> str | None:
    if isinstance(data, dict):
        for key in TEXT_FIELDS:
            if isinstance(data.get(key), str) and data[key].strip():
                return data[key]
        for value in data.values():
            if (found := _find_text(value)) is not None:
                return found
    elif isinstance(data, list):
        for value in data:
            if (found := _find_text(value)) is not None:
                return found
    return None


def _all_strings(data: Any) -> list[str]:
    if isinstance(data, str):
        return [data]
    if isinstance(data, dict):
        return [s for value in data.values() for s in _all_strings(value)]
    if isinstance(data, list):
        return [s for value in data for s in _all_strings(value)]
    return []
