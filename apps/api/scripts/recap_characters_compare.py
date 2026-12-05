"""Draw the same card twice, with the two ways of drawing the friends, so you can see them side by side before choosing.

    cd apps/api
    python scripts/recap_characters_compare.py                       # the newest card in your local database
    python scripts/recap_characters_compare.py --plan <plan id>      # a plan of your choice
    python scripts/recap_characters_compare.py --party 3 --place "Aba"   # made-up facts, no database

Makes TWO real image calls (a few cents each) with your own Google login and writes both pictures to a folder OUTSIDE the repo; nothing is
saved in the app. neutral = no gender cues (the default setting); original = the model decides how each friend looks. Choose the app's
default with SEATALL_RECAP_CHARACTERS=neutral|original.
"""
import argparse
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.env import load_env  # noqa: E402

load_env()


def facts_from_database(plan_id: str | None) -> dict:
    from sqlalchemy import select
    from app.db.models import Plan, PlanRecap
    from app.db.session import session_scope
    from app.services import recap
    with session_scope() as s:
        if plan_id:
            plan = s.get(Plan, uuid.UUID(plan_id))
        else:
            row = s.scalar(select(PlanRecap).order_by(PlanRecap.created_at.desc()).limit(1))
            plan = s.get(Plan, row.plan_id) if row else None
        if plan is None:
            raise SystemExit("no plan found: pass --plan, or --party and --place")
        return recap.facts(s, plan)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", default="")
    ap.add_argument("--party", type=int, default=0)
    ap.add_argument("--place", default="")
    ap.add_argument("--kind", default="preview", choices=["preview", "recap"])
    ap.add_argument("--out", default="recap_characters_out")
    args = ap.parse_args()
    from app.services import recap
    f = ({"place": args.place or None, "is_event": False, "outing": "restaurant", "weekday": "Friday", "party": args.party, "occasion": None}
         if args.party else facts_from_database(args.plan or None))
    print("facts:", {k: v for k, v in f.items()})
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time())
    for mode in recap.CHARACTERS:
        data, mime, model = recap.generate_image(recap.image_prompt(f, args.kind, mode))
        path = out / f"{mode}_{stamp}.{'png' if mime == 'image/png' else 'jpg'}"
        path.write_bytes(data)
        print(f"{mode:9s} -> {path} ({len(data) // 1024} KB, {model})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
