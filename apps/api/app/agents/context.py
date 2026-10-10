# app/agents/context.py
# Pulls the identity of the current turn (who is chatting, in which conversation)
# out of the LangGraph run config. These are INJECTED by the framework at invoke
# time — the LLM never sees or fills them, so it can't spoof a different user.
#
# main.py passes them as:
#   config={"configurable": {"thread_id": <memory key>, "chat_id": <chat>, "user_id": <user_id>, "run": {"plan_id": ...}}}
# thread_id is the agent's memory (the plan's id once there is a plan, else the chat's id).

from langchain_core.runnables import RunnableConfig

from app.services import clock


def current_ids(config: RunnableConfig) -> tuple[str, str]:
    """Return (user_id, chat_id) for this turn.

    `chat_id` is the chat the message belongs to (it keys plan creation and chat messages). It is NOT
    the agent's memory key: that is `thread_id`, which is the plan's id once the chat has a plan.
    """
    cfg = (config or {}).get("configurable", {}) or {}
    user_id = cfg.get("user_id") or "user_001"
    chat_id = cfg.get("chat_id") or cfg.get("group_id") or cfg.get("thread_id") or "default"
    return user_id, chat_id


def run_state(config: RunnableConfig) -> dict:
    """The mutable per-run holder, shared by every tool call of one agent run.

    It carries `plan_id`: the plan this run is about. The server resolves it before the run and the
    model never supplies it; a tool that creates or switches plans updates it, so the rest of the
    run acts on the right one.
    """
    cfg = (config or {}).get("configurable")
    if cfg is None:
        return {}
    return cfg.setdefault("run", {})


def current_plan_ref(config: RunnableConfig) -> str | None:
    return run_state(config).get("plan_id")


def bind_plan(config: RunnableConfig, plan_id: str | None) -> None:
    run_state(config)["plan_id"] = plan_id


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
