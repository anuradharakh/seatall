# app/agents/context.py
# Pulls the identity of the current turn (who is chatting, in which conversation)
# out of the LangGraph run config. These are INJECTED by the framework at invoke
# time — the LLM never sees or fills them, so it can't spoof a different user.
#
# main.py passes them as:
#   config={"configurable": {"thread_id": <group_id>, "user_id": <user_id>}}
# where thread_id doubles as the per-conversation session id (per-chat isolation).

from langchain_core.runnables import RunnableConfig


def current_ids(config: RunnableConfig) -> tuple[str, str]:
    """Return (user_id, group_id) for this turn. group_id falls back to thread_id."""
    cfg = (config or {}).get("configurable", {}) or {}
    user_id = cfg.get("user_id") or "user_001"
    group_id = cfg.get("group_id") or cfg.get("thread_id") or "default"
    return user_id, group_id
