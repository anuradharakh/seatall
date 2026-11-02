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

from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from app.db.models import Plan
from app.db.session import get_database_url, session_scope
from app.persistence.plans import record_participants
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
    return {"run": run, "people": PEOPLE, "invite_plan_id": invite_id, "invite_title": f"E2E invite {run}",
            "group_id": group["id"], "group_name": group["name"], "group_conversation_id": group["conversation_id"]}


def main() -> None:
    _local_only()
    command = sys.argv[1] if len(sys.argv) > 1 else "setup"
    if command not in ("setup", "cleanup"):
        raise SystemExit("usage: python -m scripts.e2e_seed setup|cleanup")
    print(json.dumps(setup() if command == "setup" else cleanup()))


if __name__ == "__main__":
    main()
