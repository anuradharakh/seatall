"""Data for the browser end-to-end tests (apps/mobile/e2e, `make e2e`; docs/READINESS_PLAN.md L3).

    python -m scripts.e2e_seed setup     # prints JSON: the ids the tests use
    python -m scripts.e2e_seed cleanup   # removes everything named "E2E …"

Everything it makes is named "E2E …", so cleanup never touches anyone's real plans or groups. No agent, no Gemini: the
plans are made the way the agent's tools make them (record_participants), the group the way the app does
(social.create_group). Local database only.
"""

import json
import sys
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from app.db.models import Booking, Plan
from app.db.session import get_database_url, session_scope
from app.persistence import votes
from app.persistence.plans import record_participants, save_options
from app.social import service as social
from scripts.seed import sid

PEOPLE = {h: str(sid("user", h)) for h in ("beste", "alberto", "minhae", "anu")}


def _local_only() -> None:
    url = make_url(get_database_url())
    if url.host not in ("localhost", "127.0.0.1"):
        raise SystemExit(f"Refusing: {url.host}/{url.database} is not the local database.")


def cleanup() -> dict:
    with session_scope() as s:
        plans = s.execute(text("DELETE FROM plans WHERE title LIKE 'E2E %' RETURNING id")).all()
        groups = s.execute(text("DELETE FROM groups WHERE name LIKE 'E2E %' RETURNING id")).all()
    social.directory.refresh()
    return {"plans_removed": len(plans), "groups_removed": len(groups)}


def setup() -> dict:
    cleanup()
    run = uuid.uuid4().hex[:6]
    # an invitation: Alberto plans with Beste from his private chat; Beste hasn't opened it
    thread = f"e2e-invite-{run}"
    record_participants(thread, PEOPLE["alberto"], None, [PEOPLE["alberto"], PEOPLE["beste"]])
    with session_scope() as s:
        invite = s.scalar(select(Plan).where(Plan.thread_id == thread))
        invite.title = f"E2E invite {run}"
        invite_id = str(invite.id)
    # a group Beste runs, with Alberto in it (Minhae can be added: she's Beste's friend or group mate)
    social.add_friend(PEOPLE["beste"], handle="minhae")
    group = social.create_group(PEOPLE["beste"], f"E2E Group {run}", [PEOPLE["alberto"]])
    past_group = social.create_group(PEOPLE["beste"], f"E2E Past group {run}", [PEOPLE["alberto"]])
    past_booked, past_draft = _past_plans(run, past_group)
    return {"run": run, "people": PEOPLE, "invite_plan_id": invite_id, "invite_title": f"E2E invite {run}",
            "group_id": group["id"], "group_name": group["name"], "group_conversation_id": group["conversation_id"],
            "past_booked_plan_id": past_booked, "past_draft_plan_id": past_draft,
            "past_group_conversation_id": past_group["conversation_id"]}


def _past_plans(run: str, group: dict) -> tuple[str, str]:
    """Two plans whose day has gone by (the past-plan screen, E2E-05): a table Beste booked for a group of its own
    (E2E-03 has Beste leave the other one) last week (Alberto never answered), and a draft with Anu that nobody booked (Beatrix had both votes)."""
    week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).replace(hour=23, minute=30, second=0, microsecond=0)
    places = [{"place_id": f"e2e-{n.lower()}-{run}", "name": n, "group_match_score": 80, "match_reasons": []}
              for n in ("Aba", "Beatrix", "The Dearborn")]
    record_participants(group["conversation_id"], PEOPLE["beste"], group["id"], [PEOPLE["beste"], PEOPLE["alberto"]])
    with session_scope() as s:
        booked = s.scalar(select(Plan).where(Plan.thread_id == group["conversation_id"]))
        booked.title, booked.party_size = f"E2E past booked {run}", 2
        option_id = save_options(s, booked, places[:1])[0]["option_id"]
        booked.start_at, booked.status, booked.selected_option_id = week_ago, "booked", uuid.UUID(option_id)
        s.add(Booking(plan_id=booked.id, option_id=uuid.UUID(option_id), booked_by=uuid.UUID(PEOPLE["beste"]),
                      status="confirmed", start_at=week_ago, party_size=2, booking_phone_e164="+13125550100",
                      idempotency_key=f"e2e-past-{run}", confirmation_number="SA-E2EPST"))
        booked_id = str(booked.id)
    thread = f"e2e-past-draft-{run}"
    record_participants(thread, PEOPLE["beste"], None, [PEOPLE["beste"], PEOPLE["anu"]])
    with session_scope() as s:
        draft = s.scalar(select(Plan).where(Plan.thread_id == thread))
        draft.title, draft.start_at = f"E2E past draft {run}", datetime.now(timezone.utc) + timedelta(days=1)
        ids = {o["name"]: o["option_id"] for o in save_options(s, draft, places)}
        draft_id = str(draft.id)
    for who in ("beste", "anu"):                       # votes go in while the plan is still to come
        votes.cast_vote(draft_id, PEOPLE[who], ids["Beatrix"])
    with session_scope() as s:
        s.get(Plan, uuid.UUID(draft_id)).start_at = week_ago - timedelta(days=1)
    return booked_id, draft_id


def main() -> None:
    _local_only()
    command = sys.argv[1] if len(sys.argv) > 1 else "setup"
    if command not in ("setup", "cleanup"):
        raise SystemExit("usage: python -m scripts.e2e_seed setup|cleanup")
    print(json.dumps(setup() if command == "setup" else cleanup()))


if __name__ == "__main__":
    main()
