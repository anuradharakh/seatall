"""Grok (xAI): events from X posts and the web through the Responses API (`x_search` + `web_search`).

Grok's text is untrusted. An event is kept only if it has an https link that Grok also cited; a link that is
itself an X post is kept as `unconfirmed`, any other cited page (organizer, venue, ticket page) as `official`.
The key comes from app.secrets (environment, else Secret Manager), is sent only in the Authorization header and is never logged or stored.
"""

import hashlib
import http.client
import json
import os
import re
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from app.sources.base import Window
from app.events import Event, map_category
from app.secrets import SecretUnavailable, get_secret

BASE = "https://api.x.ai/v1"
CHICAGO = ZoneInfo("America/Chicago")
CATEGORIES = {"music", "comedy_theatre", "food_drink", "festival_celebration", "arts_culture", "family", "sports", "social", "other"}
X_HOSTS = {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"}
PRICE_IN, PRICE_OUT = 2.0 / 1e6, 6.0 / 1e6            # grok-4.7 under 200k tokens, USD per token
PRICE_POST, PRICE_PROFILE, PRICE_WEB = 5.0 / 1000, 10.0 / 1000, 5.0 / 1000
MAX_HANDLES = 20
_STATUS_ID = re.compile(r"/status/(\d+)")
_TRACKING = ("utm_", "fbclid", "gclid", "mc_", "igshid")

_AREA = "Find public events in Chicago, Illinois, or in a suburb within about 30 miles of downtown Chicago (no other cities), from {start} to {end} (inclusive). Today is {today}."
_LOOK_FOR = """Only fun things a group of friends would go to together. Look for these, most wanted first:
1. FREE things: free entry or no cover, free admission days, and free food or drinks (free pizza, tacos or breakfast, free tastings, complimentary drinks, food trucks with free samples, free-food meetups).
2. Live music: concerts, DJ nights, jazz and blues nights, open mics, karaoke.
3. Get-togethers: trivia, game nights, run clubs, meetups, mixers, block parties, watch parties, social clubs.
4. Comedy and theatre: stand-up, improv, plays, musicals.
5. Food and drink: pop-ups, tastings, chef collabs, markets, happy-hour events.
6. Festivals and celebrations: holiday markets, parades, light shows, street fests.
7. Arts and culture: exhibits, gallery openings, film screenings.
8. Sports game days and watch parties.
Give a good mix of these (not all one kind, not more than 3 from one venue or account), spread over the whole date range and over different neighborhoods. Include free and paid; list the free ones first."""
_SKIP = "Skip: conferences, summits, symposia, networking, trade shows, classes, workshops, support groups, meetings, rallies, religious services, and kids-only programs."
_FIELDS = """"title": str, "category": "music|comedy_theatre|food_drink|festival_celebration|arts_culture|sports|social|other", "start": "YYYY-MM-DD or YYYY-MM-DDTHH:MM or null",
  "venue": str|null, "neighborhood": str|null, "price_text": str|null, "is_free": true|false|null, "summary": str|null"""
_PRICE_RULES = """"is_free" is true only when the source says free, no cover or free admission, false when a ticket price is shown, otherwise null. "price_text" is short: "Free", "$15", "Free entry, free pizza". "summary" is one plain sentence (max 120 characters): what it is and what makes it fun, including free food or drinks."""

PROMPT = f"""{_AREA}
{_LOOK_FOR}
{_SKIP}
Rules: only events in that date range; every event needs the https link of its organizer, venue or ticket page; if you only have an X post, use the post link and set "confirmed" to false; do not invent anything, use null when unknown. {_PRICE_RULES}
Return ONLY a JSON array (no prose), at most {{limit}} items, each:
{{{{{_FIELDS.replace("{", "{{").replace("}", "}}")}, "url": "https://...", "source": "x|web", "confirmed": true|false}}}}"""

PROMPT_X_ONLY = f"""{_AREA}
Use ONLY posts on X. {_LOOK_FOR}
{_SKIP}
Rules: only events in that date range; "post_url" is the https link of the X post you took the event from (required); "link" is the ticket, registration or event page link that the post itself contains, or null; do not invent anything, use null when unknown; prefer posts from venues, promoters, artists and organizers over fans and resellers. {_PRICE_RULES}
Return ONLY a JSON array (no prose), at most {{limit}} items, each:
{{{{{_FIELDS.replace("{", "{{").replace("}", "}}")}, "post_url": "https://x.com/...", "link": "https://..."|null}}}}"""


def _post(url: str, body: dict, headers: dict, timeout: int) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


class GrokError(Exception):
    """The call failed; the message never contains the key."""


class GrokAdapter:
    name = "grok"
    table = "grok_events"

    def __init__(self, api_key: str | None = None, model: str | None = None, handles: list[str] | None = None,
                 limit: int = 40, timeout: int = 240, post=_post, tools: tuple[str, ...] | None = None):
        self._key = api_key                                    # None: read XAI_API_KEY from the environment or Secret Manager when needed
        self.model = model or os.getenv("XAI_MODEL", "grok-4.7")
        raw_handles = handles if handles is not None else [h for h in os.getenv("GROK_HANDLES", "").split(",")]
        self.handles = [h.strip().lstrip("@") for h in raw_handles if h.strip()][:MAX_HANDLES]
        self.limit, self.timeout, self._post = limit, timeout, post
        chosen = tools if tools is not None else tuple(t.strip() for t in os.getenv("GROK_TOOLS", "x").split(","))
        self.tools = tuple(t for t in chosen if t in ("x", "web")) or ("x",)       # x = X posts only (default), web, or both
        self.last_cost_usd: float | None = None
        self.last_response: dict | None = None                 # the whole response, saved by the ingest CLI for inspection
        self.last_text: str = ""                               # the model's answer, kept so an empty result can be diagnosed
        self.last_usage: dict | None = None                    # what xAI reported (tokens, tool counts): printed by the ingest, no secrets in it
        self._cited: set[str] = set()

    def build_request(self, window: Window, today: date | None = None) -> dict:
        # from_date / to_date filter when a POST was published, not when the event happens: events in November are
        # announced in the weeks before, so look at recent posts (the event dates go in the prompt).
        today = today or date.today()
        lookback = int(os.getenv("GROK_POST_LOOKBACK_DAYS", "60"))
        x_search = {"type": "x_search", "from_date": (today - timedelta(days=lookback)).isoformat(),
                    "to_date": (today + timedelta(days=1)).isoformat()}
        if self.handles:
            x_search["allowed_x_handles"] = self.handles
        template = PROMPT if "web" in self.tools else PROMPT_X_ONLY
        prompt = template.format(start=window.start, end=window.end, today=today.isoformat(), limit=self.limit)
        tools = ([{"type": "web_search"}] if "web" in self.tools else []) + [x_search]
        return {"model": self.model, "input": prompt, "tools": tools}

    def fetch(self, window: Window) -> list[dict]:
        key = self._key
        if key is None:
            try:
                key = get_secret("XAI_API_KEY")
            except SecretUnavailable as exc:
                raise GrokError(str(exc)) from None
        if not key:
            raise GrokError("XAI_API_KEY is not set")
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        try:
            response = self._post(f"{BASE}/responses", self.build_request(window), headers, self.timeout)
        except urllib.error.HTTPError as exc:
            raise GrokError(f"HTTP {exc.code} from the xAI API") from None
        except (urllib.error.URLError, TimeoutError, ValueError, http.client.HTTPException, ConnectionError) as exc:
            # e.g. IncompleteRead: the connection dropped mid-answer. The call may still have been billed, so no automatic retry.
            raise GrokError(f"xAI request failed: {type(exc).__name__}") from None
        text, cited = text_and_citations(response)
        self.last_text, self.last_response = text, response
        self.last_usage = response.get("usage") or {}
        self.last_cost_usd = estimate_cost(self.last_usage)
        items = parse_items(text)
        return [{**item, "_cited": sorted(cited)} for item in items[: self.limit]]

    def landing_row(self, item: dict, event: Event) -> dict:
        """The typed row saved to events.grok_events (the raw answer item, with the posts Grok cited, goes with it)."""
        return {
            "event_id": event.source_id, "title": event.title, "category": event.category, "start_at": event.start_at,
            "all_day": event.all_day, "venue_name": event.venue_name, "neighborhood": event.neighborhood,
            "price_text": event.price_text, "is_free": event.is_free, "url": event.url,
            "post_url": item.get("post_url") or (event.source_url if urlsplit(event.source_url or "").netloc.lower() in X_HOSTS else None),
            "poster_handle": event.raw.get("_poster"), "link": item.get("link"), "confirmed": item.get("confirmed"),
            "cited": True, "raw": item,
        }

    def normalize(self, item: dict, window: Window) -> Event | None:
        cited = set(item.get("_cited") or [])
        post_url = item.get("post_url")
        if isinstance(post_url, str):                                # X-only answer: the cited X post is the evidence
            return self._from_x_post(item, post_url, cited, window)
        url = item.get("url")
        if not isinstance(url, str) or url not in cited:
            return None                                              # not a link Grok actually cited
        return self._build(item, url, source_url=url, official=urlsplit(url).netloc.lower() not in X_HOSTS and item.get("confirmed") is not False, window=window)

    def _from_x_post(self, item: dict, post_url: str, cited: set[str], window: Window) -> Event | None:
        parts = urlsplit(post_url)
        segments = [p for p in parts.path.split("/") if p]
        post_id = status_id(post_url)
        cited_ids = {status_id(u) for u in cited} - {None}
        if parts.netloc.lower() not in X_HOSTS or len(segments) < 3 or segments[1] != "status" or post_id not in cited_ids:
            return None                                              # must be a post Grok actually cited (matched by post id)
        handle = segments[0].lower()
        link = item.get("link")
        external = isinstance(link, str) and link.startswith("https://") and urlsplit(link).netloc.lower() not in X_HOSTS
        url = clean_link(link) if external else f"https://x.com/{segments[0]}/status/{post_id}"
        official = handle in {h.lower() for h in self.handles}       # trust comes from our account list, not from the model
        event = self._build(item, url, source_url=f"https://x.com/{segments[0]}/status/{post_id}", official=official, window=window, key=post_id)
        if event is not None:
            event.raw["_poster"] = handle
        return event

    def _build(self, item: dict, url: str, source_url: str, official: bool, window: Window, key: str | None = None) -> Event | None:
        start, all_day = parse_start(item.get("start"))
        if start is None or not window.contains(start.astimezone(CHICAGO).date()):
            return None
        title = item.get("title")
        try:
            return Event(
                title=title, category=item["category"] if item.get("category") in CATEGORIES else map_category(title),
                start_at=start, all_day=all_day, venue_name=item.get("venue"), neighborhood=item.get("neighborhood"),
                price_text=item.get("price_text"), summary=item.get("summary") if isinstance(item.get("summary"), str) else None, is_free=item.get("is_free") if isinstance(item.get("is_free"), bool) else None,
                url=url, confidence="official" if official else "unconfirmed", source="grok",
                source_id=hashlib.sha1(f"{key or url}|{str(title).lower()}|{start.date()}".encode()).hexdigest()[:16],
                source_url=source_url, raw={k: v for k, v in item.items() if k != "_cited"} | {"_cited_count": len(item.get("_cited") or [])},
            )
        except ValueError:
            return None


def replay(path, **kwargs) -> "GrokAdapter":
    """An adapter that answers from a saved response instead of calling xAI (no cost): to re-ingest after a
    parsing fix, or to test one."""
    saved = json.load(open(path))
    adapter = GrokAdapter(api_key="replay", post=lambda *a: saved, **kwargs)
    real_fetch = adapter.fetch

    def fetch(window):
        items = real_fetch(window)
        adapter.last_cost_usd = 0.0                                   # nothing was spent
        return items

    adapter.fetch = fetch
    return adapter


def status_id(url: str) -> str | None:
    """The post id in an X link. X reports citations as x.com/i/status/<id> (no account name) while the
    model writes x.com/<handle>/status/<id>, so posts are matched by id."""
    match = _STATUS_ID.search(urlsplit(url).path) if isinstance(url, str) else None
    return match.group(1) if match else None


def clean_link(url: str) -> str:
    """The link without tracking parameters (utm_*, fbclid, ...)."""
    parts = urlsplit(url)
    keep = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith(_TRACKING)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(keep), ""))


def text_and_citations(response: dict) -> tuple[str, set[str]]:
    text, urls = "", set(response.get("citations") or [])
    for item in response.get("output", []):
        for part in item.get("content") or []:
            if part.get("type") == "output_text":
                text += part.get("text", "")
                urls |= {a.get("url") for a in part.get("annotations") or [] if a.get("url")}
    return text, {u for u in urls if isinstance(u, str)}


def parse_items(text: str) -> list[dict]:
    """The JSON array in the answer (code fences tolerated); [] when it is not valid."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    first, last = text.find("["), text.rfind("]")
    if first < 0 or last < first:
        return []
    try:
        return [i for i in json.loads(text[first:last + 1]) if isinstance(i, dict)]
    except json.JSONDecodeError:
        return []


def parse_start(value) -> tuple[datetime | None, bool]:
    """(start, all_day). A date alone is an all-day event at midnight Chicago time; a time without a zone is
    Chicago time; None when unreadable."""
    if not isinstance(value, str):
        return None, False
    try:
        if "T" in value:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return (moment if moment.tzinfo else moment.replace(tzinfo=CHICAGO)), False
        return datetime.combine(date.fromisoformat(value), datetime.min.time(), tzinfo=CHICAGO), True
    except ValueError:
        return None, False


def estimate_cost(usage: dict) -> float:
    tools = usage.get("server_side_tool_usage_details") or {}
    return round(usage.get("input_tokens", 0) * PRICE_IN + usage.get("output_tokens", 0) * PRICE_OUT
                 + tools.get("x_posts_fetched", 0) * PRICE_POST + tools.get("x_users_fetched", 0) * PRICE_PROFILE
                 + tools.get("web_search_calls", 0) * PRICE_WEB, 4)
