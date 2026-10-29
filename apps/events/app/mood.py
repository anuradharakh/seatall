"""Try a mood on the stored events:  python -m app.mood "cozy date night" --days 14 [--free] [--all-confidence]

Embeds the words, then runs the normal search (filters first, then meaning). `--all` prints the starter moods to judge by eye.
"""

import argparse
from datetime import date, timedelta

from app import retrieval
from app.embed import VertexEmbedder

STARTER_MOODS = ["cozy date night", "high-energy night out with friends", "something chill and low-key", "artsy and creative",
                 "free and fun", "silly and laugh-out-loud", "festive and celebratory", "lively music and dancing"]


def find(engine, embedder, mood: str, days: int = 14, free_only: bool = False, min_confidence: str = "corroborated", limit: int = 8) -> list[dict]:
    today = date.today()
    q = retrieval.Query(start=today, end=today + timedelta(days=days), free_only=free_only, min_confidence=min_confidence, limit=limit,
                        not_before=today + timedelta(days=1), mood_vector=embedder.embed([mood])[0])
    return retrieval.search(engine, q)


def show(mood: str, rows: list[dict]) -> None:
    print(f"\n== {mood}")
    for r in rows:
        free = " FREE" if r["is_free"] else ""
        print(f"  {r['similarity']!s:>6}  {r['start_at']:%b %d}  {r['title'][:52]:52} {r['category']:<20} {(r['venue_name'] or '')[:28]}{free}")


def main() -> None:
    from app.db import get_engine
    parser = argparse.ArgumentParser()
    parser.add_argument("mood", nargs="?", help="e.g. 'cozy date night'; leave out with --all")
    parser.add_argument("--all", action="store_true", help="run the starter moods")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--free", action="store_true")
    parser.add_argument("--all-confidence", action="store_true", help="include unconfirmed events (Muse and Grok-only)")
    args = parser.parse_args()
    if not args.mood and not args.all:
        parser.error("give a mood or --all")
    engine, embedder = get_engine(), VertexEmbedder()
    for mood in STARTER_MOODS if args.all else [args.mood]:
        show(mood, find(engine, embedder, mood, args.days, args.free, "unconfirmed" if args.all_confidence else "corroborated"))


if __name__ == "__main__":
    main()
