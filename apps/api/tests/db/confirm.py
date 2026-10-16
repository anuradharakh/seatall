"""Playing the confirmation handshake in tests: a proposal, then a later message that says yes."""

import time
from datetime import datetime, timedelta, timezone


def later(cfg: dict, message: str = "yes, go ahead") -> dict:
    """The same chat in a LATER agent run: a new message from the person, with a start time after any proposal."""
    run = {"started_at": datetime.now(timezone.utc) + timedelta(milliseconds=5), "user_message": message}
    return {"configurable": {**cfg["configurable"], "run": run}}


def confirm_flow(tool, cfg: dict, message: str = "yes, go ahead", **args):
    """Call a guarded tool the way a real conversation does: the first call proposes, the person says yes
    in their next message, and the same call then goes through. Failures on the first call are returned as is."""
    first = tool.func(**args, config=cfg)
    if not first.get("needs_confirmation"):
        return first
    time.sleep(0.02)
    return tool.func(**args, config=later(cfg, message))
