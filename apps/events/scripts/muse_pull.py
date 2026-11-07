"""Load the Muse deliveries waiting in the bucket into Postgres (MUSE_INBOX=gcs; docs/events/MUSE_HOSTING_PLAN.md, G3).

    make muse-pull                 (Windows, from apps/events:  .venv\\Scripts\\python.exe -m scripts.muse_pull)
    make muse-pull ARGS=--dry-run  list what's waiting, change nothing

The bucket is MUSE_INBOX_BUCKET (or --bucket), read with your own Google login (`gcloud auth application-default login`).
Oldest first, each file is read the way the webhook reads a delivery in db mode (payload.interpret, with the day it was
received), landed with store.land (keeping its receive time) and moved to muse/done/. One compile at the end.
It stops at the first error and leaves that file in the inbox, so running it again picks up where it stopped; a file
loaded twice adds no new events (Muse's id, or title + date, decides what is a duplicate).
"""

import argparse
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from app import compile as compile_events
from app.sources.muse import MuseAdapter, store
from app.sources.muse.inbox import GcsInbox
from app.sources.muse.payload import interpret
from app.sources.muse.settings import SENDER, Settings


class PullStopped(Exception):
    def __init__(self, name: str, counts: dict):
        super().__init__(name)
        self.name, self.counts = name, counts


def pull(engine, bucket: GcsInbox, timezone: str = Settings.timezone) -> dict:
    """Load every waiting delivery. Raises PullStopped (with the file and the counts so far) at the first error."""
    counts = {"files": 0, "saved": 0, "updated": 0, "duplicates": 0, "invalid": 0}
    try:
        for name in bucket.waiting():
            try:
                file = bucket.read(name)
                received_at = datetime.fromisoformat(file["received_at"])
                raw = file["raw_body"].encode("utf-8")
                result = interpret(raw, today=received_at.astimezone(ZoneInfo(timezone)).date(), timezone=timezone)
                meta = {"content_type": file.get("content_type"), "user_agent": file.get("user_agent"), "received_at": received_at}
                landed = store.land(engine, SENDER, meta, raw, result)
                bucket.done(name)
            except Exception as exc:
                raise PullStopped(name, counts) from exc
            counts["files"] += 1
            counts["saved"] += len(landed["saved"])
            counts["updated"] += len(landed["updated"])
            counts["duplicates"] += len(landed["duplicates"])
            counts["invalid"] += len(result.invalid_events)
    finally:
        if counts["files"]:
            counts["compile"] = compile_events.compile_source(engine, MuseAdapter())    # what was loaded shows, even after a stop
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load Muse deliveries from the bucket into Postgres.")
    parser.add_argument("--bucket", default=os.getenv("MUSE_INBOX_BUCKET"), help="default: MUSE_INBOX_BUCKET")
    parser.add_argument("--dry-run", action="store_true", help="list what's waiting, change nothing")
    args = parser.parse_args(argv)
    if not args.bucket:
        parser.error("set MUSE_INBOX_BUCKET in apps/events/.env or pass --bucket")

    bucket = GcsInbox(args.bucket)
    if args.dry_run:
        names = bucket.waiting()
        print(f"{len(names)} delivery(ies) waiting in gs://{args.bucket}/muse/inbox/")
        for name in names:
            print(f"  {name}")
        return 0

    from app.db import get_engine
    try:
        counts = pull(get_engine(), bucket)
    except PullStopped as stop:
        print(f"Stopped at {stop.name} ({type(stop.__cause__).__name__}: {stop.__cause__}); it stays in the inbox. "
              f"Loaded before it: {stop.counts}", file=sys.stderr)
        return 1
    print(f"Loaded {counts['files']} delivery(ies): {counts['saved']} new event(s), {counts['updated']} updated, "
          f"{counts['duplicates']} duplicate(s), {counts['invalid']} refused.")
    if "compile" in counts:
        print(f"Compiled: {counts['compile']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
