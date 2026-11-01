"""Step 0.4 probe: does Grok's Responses API (x_search + web_search) return cited Chicago events?

Run:  apps/events/.venv/bin/python apps/events/scripts/probe_grok.py models
      apps/events/.venv/bin/python apps/events/scripts/probe_grok.py events [--from 2026-11-01 --to 2026-11-30] [--handles a,b,c]
Reads XAI_API_KEY from the environment, apps/events/.env or Google Secret Manager (app.secrets); XAI_MODEL from the environment. Never prints the key.
`models` is free. `events` makes ONE paid call (cents); it prints latency, token and tool usage and an
estimated cost, and saves the raw response to --out (default: a temp file outside the repo).
"""

import argparse
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://api.x.ai/v1"
ENV = Path(__file__).resolve().parents[1] / ".env"
PRICE_IN, PRICE_OUT = 2.0 / 1e6, 6.0 / 1e6          # grok-4.7 under 200k tokens (USD per token)
PRICE_POST, PRICE_WEB = 5.0 / 1000, 5.0 / 1000       # per post fetched / per web search call

PROMPT = """Find public events in Chicago, Illinois from {start} to {end} (inclusive). Today is {today}.
Types: live music and concerts, comedy and theatre, food and drink events (pop-ups, chef collabs), festivals and celebrations. Include free and paid.
Rules: only events in that date range; every event needs the https link of its organizer, venue or ticket page; if you only have an X post, use the post link and set "confirmed" to false; do not invent anything, use null when unknown.
Return ONLY a JSON array (no prose), at most {limit} items, each:
{{"title": str, "category": "music|comedy_theatre|food_drink|festival_celebration|other", "start": "YYYY-MM-DD or YYYY-MM-DDTHH:MM or null",
  "venue": str|null, "neighborhood": str|null, "price_text": str|null, "is_free": true|false|null, "url": "https://...", "source": "x|web", "confirmed": true|false}}"""


def load_env() -> None:
    if ENV.is_file():
        for line in ENV.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def call(method: str, path: str, body: dict | None = None, timeout: int = 180) -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.secrets import SecretUnavailable, get_secret
    try:
        key = get_secret("XAI_API_KEY")
    except SecretUnavailable as exc:
        sys.exit(str(exc))
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()[:400].replace(key, "***")
        sys.exit(f"HTTP {exc.code} from {path}: {detail}")
    except urllib.error.URLError as exc:
        sys.exit(f"Network error: {exc.reason}")


def models() -> None:
    data = call("GET", "/models")
    ids = sorted(m.get("id", "?") for m in data.get("data", []))
    print(f"{len(ids)} models. grok models:", [i for i in ids if "grok" in i][:20])


def text_and_citations(resp: dict) -> tuple[str, set[str]]:
    text, urls = "", set(resp.get("citations") or [])
    for item in resp.get("output", []):
        for part in item.get("content") or []:
            if part.get("type") == "output_text":
                text += part.get("text", "")
                urls |= {a.get("url") for a in part.get("annotations") or [] if a.get("url")}
    return text, {u for u in urls if isinstance(u, str)}


def parse_events(text: str) -> list[dict]:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end < 0:
        return []
    try:
        return [e for e in json.loads(text[start:end + 1]) if isinstance(e, dict)]
    except json.JSONDecodeError:
        return []


def events(args) -> None:
    x_tool = {"type": "x_search", "from_date": args.start, "to_date": args.end}
    if args.handles:
        x_tool["allowed_x_handles"] = [h.strip().lstrip("@") for h in args.handles.split(",") if h.strip()][:20]
    body = {"model": os.environ.get("XAI_MODEL", "grok-4.7"),
            "input": PROMPT.format(start=args.start, end=args.end, today=time.strftime("%Y-%m-%d"), limit=args.limit),
            "tools": [{"type": "web_search"}, x_tool]}
    began = time.time()
    resp = call("POST", "/responses", body, timeout=240)
    seconds = time.time() - began
    out = Path(args.out)
    out.write_text(json.dumps(resp, indent=1))

    text, cited = text_and_citations(resp)
    items = parse_events(text)
    usage = resp.get("usage") or {}
    tools = (usage.get("server_side_tool_usage_details") or {})
    cost = (usage.get("input_tokens", 0) * PRICE_IN + usage.get("output_tokens", 0) * PRICE_OUT
            + tools.get("x_posts_fetched", 0) * PRICE_POST + tools.get("web_search_calls", 0) * PRICE_WEB)
    https = [e for e in items if str(e.get("url", "")).startswith("https://")]
    in_cites = [e for e in https if e.get("url") in cited]
    print(f"model={body['model']} latency={seconds:.0f}s events={len(items)} (valid JSON: {bool(items)})")
    print(f"https url: {len(https)}  url also in citations: {len(in_cites)}  citations total: {len(cited)}")
    print("with time:", sum(1 for e in items if e.get("start") and "T" in str(e["start"])),
          " with price_text:", sum(1 for e in items if e.get("price_text")),
          " free:", sum(1 for e in items if e.get("is_free") is True),
          " confirmed:", sum(1 for e in items if e.get("confirmed") is True),
          " from x:", sum(1 for e in items if e.get("source") == "x"))
    print("usage:", {k: usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")}, "tools:", tools)
    print(f"estimated cost: ${cost:.3f}")
    for e in items[:8]:
        print(" -", str(e.get("start"))[:16], "|", str(e.get("title"))[:50], "|", str(e.get("venue"))[:24], "|", e.get("price_text"), "|", str(e.get("url"))[:60])
    print("raw response saved to", out)


def main() -> None:
    load_env()
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("models")
    e = sub.add_parser("events")
    e.add_argument("--from", dest="start", default="2026-11-01")
    e.add_argument("--to", dest="end", default="2026-11-30")
    e.add_argument("--handles", default="", help="comma separated X handles (max 20) to limit x_search")
    e.add_argument("--limit", type=int, default=15)
    e.add_argument("--out", default=str(Path(tempfile.gettempdir()) / "grok_probe_response.json"))
    args = p.parse_args()
    models() if args.cmd == "models" else events(args)


if __name__ == "__main__":
    main()
