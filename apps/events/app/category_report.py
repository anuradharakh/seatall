"""How well the Luma category rules do on the hand-labelled events (no network, no database).
    python -m app.category_report            (add --all to list every event, not only the misses)

Each labelled event says the category we want, or `drop` (work, class, civic: not for a group of friends). The rules
give a category (`sources.luma.luma_category`), then the scope filter keeps or drops it, as the compile would.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.events import Event
from app.scope import reason_to_drop
from app.sources.luma import luma_category

LABELS = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "luma_category_labels.json"


def predict(row: dict) -> str:
    """What the pipeline does with one labelled event: its category, or `drop`."""
    category = luma_category(row["title"], row.get("hosts") or [], row.get("calendar"), row.get("queries") or [])
    event = Event(title=row["title"], category=category, start_at=datetime(2030, 1, 1, tzinfo=timezone.utc), venue_name=row.get("venue"),
                  url="https://luma.com/x", source="luma", source_id=row["event_id"])
    return "drop" if reason_to_drop(event, "friends") else category


def report(path: Path = LABELS) -> dict:
    rows = json.loads(path.read_text(encoding="utf-8"))["events"]
    results = [(row, predict(row)) for row in rows]
    work = [r for r, p in results if r["label"] == "drop"]
    good = [r for r, p in results if r["label"] != "drop"]
    return {
        "events": len(rows),
        "right": sum(r["label"] == p for r, p in results),
        "work_kept": [(r["title"], p) for r, p in results if r["label"] == "drop" and p != "drop"],
        "good_dropped": [r["title"] for r, p in results if r["label"] != "drop" and p == "drop"],
        "wrong_category": [(r["title"], p, r["label"]) for r, p in results if r["label"] != "drop" and p not in ("drop", r["label"])],
        "work": len(work), "good": len(good), "all": [(r["title"], p, r["label"]) for r, p in results],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--all", action="store_true", help="list every event")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")          # titles have emoji; a Windows console is cp1252
    out = report()
    print(f"{out['right']} of {out['events']} right ({out['right'] / out['events']:.0%})")
    print(f"work events kept:  {len(out['work_kept'])} of {out['work']}")
    for title, got in out["work_kept"]:
        print(f"   {title}  ->  {got}")
    print(f"good events dropped: {len(out['good_dropped'])} of {out['good']}")
    for title in out["good_dropped"]:
        print(f"   {title}")
    print(f"good events, wrong category: {len(out['wrong_category'])}")
    for title, got, want in out["wrong_category"]:
        print(f"   {title}  ->  {got} (want {want})")
    if args.all:
        for title, got, want in out["all"]:
            print(f"{'ok ' if got == want else 'NO '} {got:<22} {want:<22} {title}")


if __name__ == "__main__":
    main()
