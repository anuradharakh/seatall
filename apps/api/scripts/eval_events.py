"""Measure how events are ranked for a group: pairwise accuracy on hard-negative pairs, and the top-3 leak rate.

    make eval-events ARGS=snapshot    # freeze today's events (+ their embeddings) and embed each query's moods (Vertex)
    make eval-events ARGS=suggest     # write evals/events/pairs_candidates.csv for people to review
    make eval-events ARGS=accept      # the reviewed rows (keep = y / flip) -> evals/events/pairs.csv
    make eval-events                  # run: every variant on the snapshot, offline

The snapshot freezes what the table held and "today", so a later ingest never changes the result. The ranking is the
app's own: events_search.search() runs on the snapshot (only the database read is replaced), so the eval cannot drift
from what people see. Mood texts come from curated._mood, the same words Home's "Picked for ..." uses.

Two results (evals/events/README.md):
- pairwise accuracy: of the agreed pairs (an event that is clearly right for a query and a look-alike that is clearly
  wrong), the share where the right one ranks higher. Checked twice: by meaning only (the mood's similarity) and by the
  final ranking (meaning + soon + confidence + free). Random = 50%.
- top-3 leak rate: the share of queries whose top 3 holds an event agreed to be wrong for it (pairs.csv's losers and
  bad.csv). What reaches the chat's list and Home's pool.
"""

import argparse
import csv
import json
import math
import random
import re
import sys
import time
import warnings
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

HERE = Path(__file__).resolve().parents[1] / "evals" / "events"
QUERIES = HERE / "queries.json"
SNAPSHOT = HERE / "snapshot.json"
CANDIDATES = HERE / "pairs_candidates.csv"
PAIRS = HERE / "pairs.csv"
BAD = HERE / "bad.csv"
VARIANTS = ("current", "names", "examples", "no_mood", "random")
RANDOM_SEEDS = 200
TOP = 3
PAIR_FIELDS = ["pair_id", "query_id", "type", "winner_id", "winner_title", "loser_id", "loser_title", "note"]

# Words that mark an event as work or business, not an outing (suggestions only: people decide).
WORK = re.compile(r"\b(meetup|networking|founders?|start-?ups?|innovation|econom\w*|compute|cpu|cyber\w*|ai|agents?|n8n|claude code|"
                  r"accountants?|agency|lunch club|creator lab|content creation|brand building|goal setting|communication|pmm|"
                  r"gala|launch|masterclass|portfolio|field hub|webinar|conference|summit|panel|b2b|saas|sales)\b", re.I)
# Which event categories each outing type is mostly listed under (suggestions only).
LIKES = {"concert_festival": {"music"}, "show_theater_comedy_drag_opera": {"comedy_theatre"}, "museum_gallery_exhibit": {"arts_culture"},
         "activity_venue": {"social"}, "karaoke": {"social", "music"}, "park_beach_lakefront": {"festival_celebration", "family"},
         "bar": {"food_drink", "social"}, "sports_event": {"sports"}, "seasonal_event": {"festival_celebration"},
         "meetup_community_event": {"social"}}


# ── queries and moods ────────────────────────────────────────────────────────

def load_queries(path: Path = QUERIES) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["queries"]


def moods(query: dict) -> dict[str, str]:
    """The query's mood texts: `names` is curated._mood (the outing names, 2026-11-17; since 2026-11-18 Home's fallback),
    `examples` the text before that (each outing's example words joined), kept to compare against."""
    from app.registry import outings
    from app.services import curated
    examples = [str((o.facts or {}).get("examples") or "") or o.name for k in query["outings"][:4] if (o := outings.lookup(k))]
    return {"names": curated._mood([query["outings"]]), "examples": "; ".join(examples)}


# ── snapshot ─────────────────────────────────────────────────────────────────

COLUMNS = ("id", "title", "category", "start_at", "end_at", "all_day", "timezone", "venue_name", "neighborhood", "address",
           "price_text", "is_free", "url", "summary", "confidence", "sources", "series_key")


def take_snapshot() -> None:
    from sqlalchemy import text
    from app.services import events_search
    from app.services.clock import VENUE_TZ, today_in
    sql = f"SELECT {', '.join('e.' + c for c in COLUMNS)}, e.embedding::text AS embedding FROM events.seatall_events e WHERE e.status = 'active'"
    with events_search._engine().connect() as conn:
        rows = [dict(r) for r in conn.execute(text(sql)).mappings()]
    events = []
    for r in rows:
        e = {c: (r[c].isoformat() if isinstance(r[c], datetime) else str(r[c]) if c == "id" else r[c]) for c in COLUMNS}
        e["embedding"] = [round(float(v), 6) for v in r["embedding"].strip("[]").split(",")] if r["embedding"] else None
        events.append(e)
    texts = sorted({m for q in load_queries() for m in moods(q).values()})
    vectors = {}
    for t in texts:
        v = None
        for attempt in range(3):                                 # a one-off network error is common; three tries
            if (v := events_search.embed_mood(t)) is not None:
                break
            time.sleep(2 * (attempt + 1))
        if v is None:
            sys.exit("Could not embed the moods (Vertex): run `gcloud auth application-default login` and try again.")
        vectors[t] = [round(x, 6) for x in v]
    table = events_search.outing_vectors()
    if table is None:
        sys.exit("Could not embed the outings (Vertex): run `gcloud auth application-default login` and try again.")
    SNAPSHOT.write_text(json.dumps({"taken_on": today_in(VENUE_TZ).isoformat(), "events": events, "moods": vectors,
                                    "outings": {k: [round(x, 6) for x in v] for k, v in table.items()}}), encoding="utf-8")
    print(f"snapshot: {len(events)} events, {len(vectors)} moods, today = {today_in(VENUE_TZ)} -> {SNAPSHOT}")


def load_snapshot(path: Path = SNAPSHOT) -> dict:
    if not path.exists():
        sys.exit(f"No snapshot at {path}: run `make eval-events ARGS=snapshot` first.")
    snap = json.loads(path.read_text(encoding="utf-8"))
    for e in snap["events"]:
        for k in ("start_at", "end_at"):
            e[k] = datetime.fromisoformat(e[k]) if e[k] else None
        e["embedding"] = _unit(e["embedding"]) if e["embedding"] else None
    snap["taken_on"] = date.fromisoformat(snap["taken_on"])
    snap["moods"] = {t: _unit(v) for t, v in snap["moods"].items()}
    snap["outings"] = {k: _unit(v) for k, v in snap.get("outings", {}).items()}     # one per outing, by its name
    return snap


def _unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n else v


def _cos(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


# ── ranking on the snapshot (the app's own search) ───────────────────────────

@contextmanager
def _reading(events: list[dict]):
    """events_search reads `events` instead of the database (the same filters as its SQL; no keywords are used here)."""
    from app.services import events_search as es
    real = es._candidates

    def fake(_engine, lo, hi, free_only, categories, _keywords, _area, vector, with_embedding=False):
        rows = [dict(e, text_rank=0, similarity=_cos(vector, e["embedding"]) if vector is not None and e["embedding"] else None)
                for e in events if (e["end_at"] or e["start_at"]) >= lo and e["start_at"] < hi
                and (not categories or e["category"] in categories) and (not free_only or e["is_free"] is True)]
        if vector is not None:
            rows.sort(key=lambda r: (r["similarity"] is None, -(r["similarity"] or 0), r["start_at"]))
        else:
            rows.sort(key=lambda r: r["start_at"])
        return rows[:es.CANDIDATES]

    es._candidates = fake
    try:
        yield
    finally:
        es._candidates = real


def ranking(snap: dict, query: dict, variant: str, seed: int = 0) -> list[str]:
    """Event ids in the order the search lists them for this query (after its one-per-series and two-per-venue rules)."""
    from app.services import events_search as es
    from app.registry import outings
    events = snap["events"]
    mood = "" if variant == "no_mood" else moods(query)["examples" if variant == "examples" else "names"]
    interests = query.get("picked", query["outings"]) if variant == "current" else None
    names = {o.name: v for k, v in snap.get("outings", {}).items() if (o := outings.lookup(k))}
    with _reading(events):
        found = es.search(mood=mood, interests=interests, limit=len(events), today=snap["taken_on"],
                          embed=lambda t: names.get(t) or snap["moods"].get(t))["events"]
    ids = [e["id"] for e in found]
    if variant == "random":
        random.Random(seed).shuffle(ids)
    return ids


def similarity(snap: dict, query: dict, variant: str) -> dict[str, float]:
    """Each event's closeness in meaning to the query's mood (level 1: no weights, no window)."""
    vector = snap["moods"].get(moods(query)["examples" if variant == "examples" else "names"])
    return {e["id"]: _cos(vector, e["embedding"]) for e in snap["events"] if e["embedding"] and vector}


# ── scoring ──────────────────────────────────────────────────────────────────

def pair_result(order: list[str], winner: str, loser: str) -> bool | None:
    """True if the winner is listed above the loser (an unlisted event is below every listed one); None if neither is listed."""
    pos = {e: i for i, e in enumerate(order)}
    w, lo = pos.get(winner, math.inf), pos.get(loser, math.inf)
    return None if w == lo == math.inf else w < lo


def leaked(order: list[str], bad: set[str], top: int = TOP) -> list[str]:
    return [e for e in order[:top] if e in bad]


def wilson(k: float, n: int) -> tuple[float, float]:
    """95% interval for a share k/n (honest for small n)."""
    if not n:
        return (0.0, 0.0)
    p, z = k / n, 1.96
    mid, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, mid - half), min(1.0, mid + half))


def bad_sets(pairs: list[dict], bad_rows: list[dict]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for p in pairs:
        out.setdefault(p["query_id"], set()).add(p["loser_id"])
    for b in bad_rows:
        out.setdefault(b["query_id"], set()).add(b["event_id"])
    return out


def evaluate(snap: dict, queries: list[dict], pairs: list[dict], bad_rows: list[dict]) -> dict:
    """{variant: {pairs: {right, counted, skipped, by_type}, meaning: {...}, leak: {queries_leaked, of, leaks}}}."""
    by_id = {q["id"]: q for q in queries}
    bad = bad_sets(pairs, bad_rows)
    asked = [q for q in queries if q["id"] in bad]                 # a leak can only be judged where something is agreed wrong
    out = {}
    for variant in VARIANTS:
        seeds = range(RANDOM_SEEDS) if variant == "random" else [0]
        orders = {q["id"]: [ranking(snap, q, variant, s) for s in seeds] for q in queries if q["id"] in bad or any(p["query_id"] == q["id"] for p in pairs)}
        right = counted = skipped = 0.0
        by_type: dict[str, list[float]] = {}
        fails = []
        for p in pairs:
            results = [pair_result(o, p["winner_id"], p["loser_id"]) for o in orders[p["query_id"]]]
            results = [r for r in results if r is not None]
            if not results:
                skipped += 1
                continue
            share = sum(results) / len(results)
            right, counted = right + share, counted + 1
            t = by_type.setdefault(p["type"], [0.0, 0])
            t[0], t[1] = t[0] + share, t[1] + 1
            if share < 0.5:
                fails.append(p)
        meaning = None
        if variant in ("names", "examples"):
            ok = n = 0
            for p in pairs:
                sims = similarity(snap, by_id[p["query_id"]], variant)
                if p["winner_id"] in sims and p["loser_id"] in sims:
                    ok, n = ok + (sims[p["winner_id"]] > sims[p["loser_id"]]), n + 1
            meaning = {"right": ok, "counted": n}
        leaked_q, leaks = 0.0, []
        for q in asked:
            hits = [leaked(o, bad[q["id"]]) for o in orders[q["id"]]]
            leaked_q += sum(bool(h) for h in hits) / len(hits)
            if variant != "random":
                leaks += [(q["id"], e) for e in hits[0]]
        out[variant] = {"pairs": {"right": right, "counted": int(counted), "skipped": int(skipped), "by_type": by_type, "fails": fails},
                        "meaning": meaning, "leak": {"queries_leaked": leaked_q, "of": len(asked), "leaks": leaks}}
    return out


def report(results: dict, titles: dict[str, str]) -> str:
    pct = lambda k, n: f"{100 * k / n:5.1f}%" if n else "   n/a"                       # noqa: E731
    ci = lambda k, n: "[{:.0f}-{:.0f}]".format(*(100 * x for x in wilson(k, n))) if n else ""   # noqa: E731
    lines = [f"{'variant':14} {'pairwise (ranking)':24} {'pairwise (meaning)':20} {'top-3 leak rate':20}"]
    for v, r in results.items():
        p, m, lk = r["pairs"], r["meaning"], r["leak"]
        lines.append(f"{v:14} {pct(p['right'], p['counted'])} {ci(p['right'], p['counted']):9} n={p['counted']:<5} "
                     f"{(pct(m['right'], m['counted']) + ' n=' + str(m['counted'])) if m else '   n/a':20} "
                     f"{pct(lk['queries_leaked'], lk['of'])} ({lk['queries_leaked']:.1f} of {lk['of']} queries)")
    cur = results["current"]
    lines.append("\ncurrent, pairwise by type:")
    for t, (k, n) in sorted(cur["pairs"]["by_type"].items()):
        lines.append(f"  {t:16} {pct(k, n)}  n={n}")
    if cur["pairs"]["skipped"]:
        lines.append(f"  ({cur['pairs']['skipped']} pairs not counted: neither event is in the query's two weeks)")
    if cur["pairs"]["fails"]:
        lines.append("\ncurrent, pairs it gets wrong:")
        lines += [f"  {p['pair_id']:5} {p['query_id']:15} {p['type']:14} {p['winner_title'][:40]!r} below {p['loser_title'][:40]!r}"
                  for p in cur["pairs"]["fails"]]
    if cur["leak"]["leaks"]:
        lines.append("\ncurrent, leaks into the top 3:")
        lines += [f"  {q:15} {titles.get(e, e)[:70]}" for q, e in cur["leak"]["leaks"]]
    return "\n".join(lines)


# ── suggesting pairs for review ──────────────────────────────────────────────

def suggest(snap: dict, queries: list[dict], per_type: int = 3) -> list[dict]:
    """Look-alike pairs to review. Each wrong-looking event is paired with the right-looking one CLOSEST IN MEANING to it,
    whichever ranks higher today, so the set is not picked by where the ranking fails (that would make it look worse)."""
    events = {e["id"]: e for e in snap["events"]}
    rows, n = [], 0
    for q in queries:
        sims = similarity(snap, q, "current")
        window = [i for i in ranking(snap, q, "current")]                      # the query's two weeks, any order
        liked = set().union(*(LIKES.get(k, set()) for k in q["outings"]))
        work = lambda e: bool(WORK.search(f"{e['title']} {e.get('summary') or ''}"))           # noqa: E731
        long_run = lambda e: bool(e["end_at"]) and e["end_at"] - e["start_at"] > timedelta(days=7)   # noqa: E731
        good = [i for i in window if not work(events[i]) and events[i]["category"] in liked]      # exhibits are right for museums
        one_night = [i for i in good if not long_run(events[i])]
        kinds = [("work_vs_fun", [i for i in window if work(events[i])], good)]
        if q["id"] == "meetups":                                               # the control: here the meetup should win
            kinds = [("work_vs_fun", [i for i in window if not work(events[i]) and events[i]["category"] != "social"],
                      [i for i in window if work(events[i]) and "meetup" in events[i]["title"].lower()])]
        else:                                                                  # a run in a liked category may well be right: not a clear loser
            kinds += [("long_run", [i for i in window if long_run(events[i]) and events[i]["category"] not in liked], one_night),
                      ("free_trap", [i for i in window if events[i]["is_free"] and events[i]["category"] not in liked
                                     and not work(events[i]) and not long_run(events[i])], [i for i in good if events[i]["is_free"] is not True])]
        used = set()                                                           # each event once per query, as winner or loser
        for kind, losers, winners in kinds:
            for lo in [i for i in sorted(losers, key=lambda i: -sims.get(i, 0)) if i not in used][:per_type]:
                options = [w for w in winners if w not in used and w != lo]
                if not options:
                    break
                w = min(options, key=lambda i: abs(sims.get(i, 0) - sims.get(lo, 0)))
                used.add(w)
                n += 1
                rows.append({"pair_id": f"p{n}", "query_id": q["id"], "type": kind, "winner_id": w, "winner_title": events[w]["title"],
                             "loser_id": lo, "loser_title": events[lo]["title"], "note": "", "keep": ""})
    return rows


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]


def accept(rows: list[dict]) -> list[dict]:
    """The reviewed candidates: keep = y (as suggested) or flip (the other event is the right one); anything else is dropped."""
    out = []
    for r in rows:
        keep = (r.get("keep") or "").strip().lower()
        if keep == "flip":
            r = {**r, "winner_id": r["loser_id"], "winner_title": r["loser_title"], "loser_id": r["winner_id"], "loser_title": r["winner_title"]}
        if keep in ("y", "yes", "flip"):
            out.append({k: r.get(k, "") for k in PAIR_FIELDS})
    return out


def validate(pairs: list[dict], bad_rows: list[dict], queries: list[dict], event_ids: set[str] | None = None) -> list[str]:
    """Problems in the pair and bad files (unknown query or event, duplicate id, a pair with itself)."""
    qids, seen, problems = {q["id"] for q in queries}, set(), []
    for p in pairs:
        if p["pair_id"] in seen:
            problems.append(f"{p['pair_id']}: duplicate pair_id")
        seen.add(p["pair_id"])
        if p["query_id"] not in qids:
            problems.append(f"{p['pair_id']}: unknown query {p['query_id']!r}")
        if p["winner_id"] == p["loser_id"]:
            problems.append(f"{p['pair_id']}: winner and loser are the same event")
        if event_ids is not None and not {p["winner_id"], p["loser_id"]} <= event_ids:
            problems.append(f"{p['pair_id']}: an event is not in the snapshot")
    for b in bad_rows:
        if b["query_id"] not in qids:
            problems.append(f"bad.csv: unknown query {b['query_id']!r}")
        if event_ids is not None and b["event_id"] not in event_ids:
            problems.append(f"bad.csv: {b['event_id']} is not in the snapshot")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", nargs="?", default="run", choices=("snapshot", "suggest", "accept", "run"))
    ap.add_argument("--pairs", type=Path, default=PAIRS, help="the pairs to score (default evals/events/pairs.csv)")
    args = ap.parse_args()
    warnings.filterwarnings("ignore", message="Your application has authenticated using end user credentials")
    from app.env import load_env
    load_env()
    if args.step == "snapshot":
        take_snapshot()
        return 0
    snap, queries = load_snapshot(), load_queries()
    if args.step == "suggest":
        if CANDIDATES.exists():
            sys.exit(f"{CANDIDATES} exists (someone may be reviewing it): move it away first.")
        rows = suggest(snap, queries)
        write_csv(CANDIDATES, rows, PAIR_FIELDS + ["keep"])
        print(f"{len(rows)} suggested pairs -> {CANDIDATES}\nReview each row: keep = y, flip (the other one is right) or leave blank to drop; "
              f"set `type` if it is a different kind; then `make eval-events ARGS=accept`.")
        return 0
    if args.step == "accept":
        pairs = accept(read_csv(CANDIDATES)) + [p for p in read_csv(PAIRS) if p["pair_id"].startswith("h")]   # h* = written by hand
        write_csv(PAIRS, pairs, PAIR_FIELDS)
        print(f"{len(pairs)} pairs -> {PAIRS}")
        return 0
    pairs, bad_rows = read_csv(args.pairs), read_csv(BAD)
    problems = validate(pairs, bad_rows, queries, {e["id"] for e in snap["events"]})
    if problems:
        print("\n".join(problems))
        return 1
    if not pairs:
        sys.exit(f"No agreed pairs in {args.pairs} yet: `ARGS=suggest`, review, then `ARGS=accept`.")
    print(f"snapshot of {snap['taken_on']} ({len(snap['events'])} events), {len(pairs)} pairs, {len(queries)} queries\n")
    print(report(evaluate(snap, queries, pairs, bad_rows), {e["id"]: e["title"] for e in snap["events"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
