"""Record what Luma really returns, so normalize.py is written against real data (EV1).

    python -m scripts.capture                       # jazz, food, tech in Chicago, next 14 days
    python -m scripts.capture --query "comedy" --query "wine" --city Chicago --days 30

Opens a browser to sign in to Luma (the SeatAll account), then writes to tests/fixtures/:
  luma_tools.json           every tool's name and description, plus the discovery tools' input schemas
  luma_search_<query>.json  the arguments sent and the raw search_events result
and prints whether Luma's token has a refresh token and when it expires (never the token itself).

Look over the files before committing them: they should hold public event data only.
"""

import argparse
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import config
from app.luma_client import SEARCH_TOOL, connect, discovery_tools, search_args, search_events

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
DEFAULT_QUERIES = ["jazz", "food", "tech"]


def _write(name: str, data) -> Path:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    path = FIXTURES / name
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return path


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "query"


async def capture(queries: list[str], city: str, days: int) -> None:
    today = datetime.now(timezone.utc).date()
    end = today + timedelta(days=days)
    async with connect() as (client, auth):
        tools = await client.list_tools()
        discovery = discovery_tools(tools)
        print("Luma tools:", ", ".join(t.name for t in tools))
        print("Discovery tools:", ", ".join(t.name for t in discovery) or "none")
        _write("luma_tools.json", {
            "tools": [{"name": t.name, "description": t.description} for t in tools],
            "discovery": [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
                          for t in discovery],
        })
        if SEARCH_TOOL not in {t.name for t in discovery}:
            raise SystemExit(f"{SEARCH_TOOL} is not among the discovery tools; see luma_tools.json.")

        for query in queries:
            args = search_args(query, city, today, end)
            result = await search_events(client, args)
            path = _write(f"luma_search_{_slug(query)}.json", {
                "tool": SEARCH_TOOL,
                "args": args,
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "is_error": result.is_error,
                "content": [block.model_dump(mode="json") for block in result.content],
                "structured_content": result.structured_content,
            })
            print(f"{query!r}: {'ERROR' if result.is_error else 'ok'} -> {path.name}")

        token = await auth.token_storage_adapter.get_tokens()
        if token is None:
            print("Token: none stored")
        else:
            print(f"Token: refresh token {'yes' if token.refresh_token else 'no'}, "
                  f"expires_in={token.expires_in}, scope={token.scope}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--query", action="append", help="Search text (repeatable; default: jazz, food, tech)")
    parser.add_argument("--city", default=config.DEFAULT_CITY)
    parser.add_argument("--days", type=int, default=14)
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be positive")
    queries = [q.strip() for q in (args.query or DEFAULT_QUERIES) if q.strip()]
    asyncio.run(capture(queries, args.city, args.days))


if __name__ == "__main__":
    main()
