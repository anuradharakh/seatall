# app/agents/context.py
# Pulls the identity of the current turn (who is chatting, in which conversation)
# out of the LangGraph run config. These are INJECTED by the framework at invoke
# time — the LLM never sees or fills them, so it can't spoof a different user.
#
# main.py passes them as:
#   config={"configurable": {"thread_id": <group_id>, "user_id": <user_id>}}
# where thread_id doubles as the per-conversation session id (per-chat isolation).

from langchain_core.runnables import RunnableConfig

from app.services import clock


def current_ids(config: RunnableConfig) -> tuple[str, str]:
    """Return (user_id, group_id) for this turn. group_id falls back to thread_id."""
    cfg = (config or {}).get("configurable", {}) or {}
    user_id = cfg.get("user_id") or "user_001"
    group_id = cfg.get("group_id") or cfg.get("thread_id") or "default"
    return user_id, group_id


def current_timezones(config: RunnableConfig) -> tuple[str, str]:
    """Return (user_tz, venue_tz) for this turn, both valid IANA names.

    user_tz is where the person is sitting right now (from their device); venue_tz
    is where the outing happens. Injected like the ids above, so the model can't
    talk the agent into resolving dates against a different clock.
    """
    cfg = (config or {}).get("configurable", {}) or {}
    venue_tz = clock.normalize_tz(cfg.get("venue_timezone"), clock.VENUE_TZ)
    user_tz = clock.normalize_tz(cfg.get("user_timezone"), venue_tz)
    return user_tz, venue_tz
